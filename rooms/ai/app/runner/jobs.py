# rooms/ai/app/runner/jobs.py — the job queue: one FIFO of at most 64 jobs
# (and 64 MB of attached pictures and documents) and two worker threads, of
# which the setting "jobs at a time" lets one or both run (read again for
# every job). A JobSpec is what the API hands over after its checks; a Job
# is the queue's record of it, whose to_dict() GET /ai/api/jobs/<id> answers; an
# Outcome is what the runner returns. Finished jobs stay 60 minutes in
# memory without their prompt, system text and attachments (Job.release)
# and are gone after that (404 unknown_job). A queued job can be cancelled
# at once; a running one is ended (its `claude -p` process group killed).
# The log holds counts and error classes only: one line per finished job
# with its state, kind, seconds and token counts, never a prompt or answer.

import collections
import secrets
import threading
import time
from datetime import datetime, timezone

from runner import cli

MAX_JOBS = 64
MAX_BYTES = 64 * 1024 * 1024
KEEP_SECONDS = 3600
WORKERS = 2
CANCELLED = "Cancelled."


def log(line):
    print(line, flush=True)


def utc_now_text():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id():
    """A job id: 16 hex characters."""
    return secrets.token_hex(8)


class QueueFull(Exception):
    """The queue holds 64 jobs or 64 MB of attachments already."""


class JobSpec:
    """What a job asks for; `images` and `documents` are lists of
    (media_type, base64 text) checked by the API."""

    def __init__(self, kind="none", system="", prompt="", images=(),
                 documents=(), model="", effort="", schema=None):
        self.kind = kind
        self.system = system or ""
        self.prompt = prompt
        self.images = list(images or [])
        self.documents = list(documents or [])
        self.model = model or ""
        self.effort = effort or ""
        self.schema = schema

    def attached_bytes(self):
        return sum(len(data) for _, data in self.images + self.documents)


Outcome = collections.namedtuple(
    "Outcome", ["state", "text", "data", "error", "error_code", "usage_in",
                "usage_out", "model", "cost"])
Outcome.__new__.__defaults__ = ("", None, "", "", 0, 0, "", 0.0)


def failed(code, sentence, usage_in=0, usage_out=0):
    return Outcome("failed", "", None, sentence, code, usage_in, usage_out)


class Job:
    """The queue's record of one job."""

    def __init__(self, spec, job_id=None):
        self.id = job_id or new_id()
        self.state = "queued"
        self.spec = spec
        self.created = utc_now_text()
        self.started = None
        self.finished = None
        self.outcome = None
        self.model = spec.model
        self.position = 0
        self.started_at = None       # the queue's clock
        self.finished_at = None
        self.call = None             # the running cli.Call (cancel)
        self.cancelled = False

    def release(self):
        """Drop the words and attachments of a finished job."""
        self.spec.images, self.spec.documents = [], []
        self.spec.prompt = self.spec.system = ""
        self.spec.schema = None
        self.call = None

    def seconds(self):
        if self.started_at is None or self.finished_at is None:
            return 0.0
        return max(0.0, self.finished_at - self.started_at)

    def to_dict(self):
        out = {"id": self.id, "state": self.state, "engine": "claude",
               "model": self.model, "kind": self.spec.kind,
               "created": self.created, "started": self.started,
               "finished": self.finished}
        if self.state == "queued":
            out["position"] = self.position
        outcome = self.outcome
        if outcome is not None:
            if outcome.state in ("done", "refused"):
                out["text"] = outcome.text
                if outcome.data is not None:
                    out["data"] = outcome.data
            if outcome.error:
                out["error"] = outcome.error
                out["error_code"] = outcome.error_code
            out["usage"] = {"input_tokens": outcome.usage_in,
                            "output_tokens": outcome.usage_out}
            out["cost_usd"] = round(outcome.cost or 0.0, 6)
        return out


class Queue:
    """See the header. `limit` answers how many jobs may run at once."""

    def __init__(self, runner, on_finished=None, limit=lambda: WORKERS,
                 max_jobs=MAX_JOBS, max_bytes=MAX_BYTES,
                 keep_seconds=KEEP_SECONDS, clock=time.monotonic):
        self._runner = runner
        self._on_finished = on_finished
        self._limit = limit
        self.max_jobs = max_jobs
        self.max_bytes = max_bytes
        self.keep_seconds = keep_seconds
        self._clock = clock
        self._cond = threading.Condition(threading.Lock())
        self._queue = collections.deque()
        self._running = {}
        self._finished = {}
        self._threads = []
        self._stopping = False

    # -- the API's side -----------------------------------------------------------

    def post(self, spec, job_id=None):
        with self._cond:
            self._sweep_locked()
            if len(self._queue) >= self.max_jobs:
                raise QueueFull()
            queued = sum(job.spec.attached_bytes() for job in self._queue)
            if queued + spec.attached_bytes() > self.max_bytes:
                raise QueueFull()
            job = Job(spec, job_id)
            self._queue.append(job)
            self._reposition()
            self._cond.notify_all()
            return job

    def get(self, job_id):
        with self._cond:
            self._sweep_locked()
            if job_id in self._running:
                return self._running[job_id]
            for job in self._queue:
                if job.id == job_id:
                    return job
            return self._finished.get(job_id)

    def cancel(self, job_id):
        """'cancelled' (a queued job), 'stopping' (a running one, ended now)
        or 'missing'."""
        with self._cond:
            running = self._running.get(job_id)
            if running is not None:
                running.cancelled = True
                call = running.call
            else:
                for job in self._queue:
                    if job.id == job_id:
                        self._queue.remove(job)
                        self._reposition()
                        break
                else:
                    return "missing"
        if running is not None:
            if call is not None:
                call.cancel()
            return "stopping"
        self._finish(job, failed("cancelled", CANCELLED))
        return "cancelled"

    def counts(self):
        with self._cond:
            return {"queued": len(self._queue), "running": len(self._running),
                    "limit": self._safe_limit()}

    def length(self):
        with self._cond:
            return len(self._queue)

    def sweep(self):
        with self._cond:
            return self._sweep_locked()

    def wake(self):
        """Look at the limit again (after the setting changed)."""
        with self._cond:
            self._cond.notify_all()

    def _sweep_locked(self):
        now = self._clock()
        old = [job_id for job_id, job in self._finished.items()
               if job.finished_at is not None
               and now - job.finished_at > self.keep_seconds]
        for job_id in old:
            del self._finished[job_id]
        return len(old)

    def _reposition(self):
        for position, job in enumerate(self._queue):
            job.position = position

    def _safe_limit(self):
        try:
            return max(1, min(WORKERS, int(self._limit())))
        except Exception:  # a broken setting runs one job
            return 1

    # -- the workers ----------------------------------------------------------------

    def start(self):
        with self._cond:
            self._stopping = False
            self._threads = [t for t in self._threads if t.is_alive()]
            while len(self._threads) < WORKERS:
                thread = threading.Thread(target=self._work, daemon=True,
                                          name="ai-jobs-%d" % len(self._threads))
                self._threads.append(thread)
                thread.start()

    def stop(self):
        with self._cond:
            self._stopping = True
            self._cond.notify_all()
            threads = list(self._threads)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(timeout=5)

    def _work(self):
        while True:
            with self._cond:
                while not self._stopping and (
                        not self._queue or len(self._running) >= self._safe_limit()):
                    self._cond.wait(timeout=5)
                if self._stopping:
                    return
                job = self._queue.popleft()
                self._reposition()
                job.state = "running"
                job.position = None
                job.started = utc_now_text()
                job.started_at = self._clock()
                self._running[job.id] = job
            outcome = self._run(job)
            if job.cancelled and outcome.state != "done":
                outcome = failed("cancelled", CANCELLED, outcome.usage_in,
                                 outcome.usage_out)
            self._finish(job, outcome)

    def _run(self, job):
        """The runner, guarded: a raising runner never stops the worker."""
        try:
            outcome = self._runner(job)
        except Exception as error:  # the worker must live on
            log("ai: job error %s" % type(error).__name__)
            return failed("job_error", "The job failed (%s)." % type(error).__name__)
        if not isinstance(outcome, Outcome):
            return failed("job_error", "The job failed (NoOutcome).")
        return outcome

    def _finish(self, job, outcome):
        job.outcome = outcome
        job.state = outcome.state
        job.model = outcome.model or job.model
        job.finished = utc_now_text()
        job.finished_at = self._clock()
        if job.started_at is None:
            job.started_at = job.finished_at
        job.release()
        if self._on_finished is not None:
            try:
                self._on_finished(job, outcome)
            except Exception as error:  # counted, never raised
                log("ai: job hook error %s" % type(error).__name__)
        with self._cond:
            self._running.pop(job.id, None)
            self._finished[job.id] = job
            self._cond.notify_all()
        log("ai: job %s kind=%s %.1f s in=%d out=%d"
            % (job.state, job.spec.kind, job.seconds(), outcome.usage_in,
               outcome.usage_out))


def run_job(app):
    """The runner for Queue: the checks before a call, then the call."""

    def runner(job):
        spec = job.spec
        if not app.claude.verified():
            return failed("no_claude", cli.NO_CLAUDE)
        if app.layout.logged_in() is False:
            return failed("no_login", cli.NO_LOGIN)
        call = cli.Call(app.layout, spec.system,
                        cli.content_blocks(spec.prompt, spec.images, spec.documents),
                        spec.model, spec.effort, spec.schema)
        job.call = call
        if job.cancelled:
            return failed("cancelled", CANCELLED)
        try:
            answer = call.run()
        except cli.CallError as error:
            return failed(error.code, error.sentence,
                          error.usage.get("input_tokens", 0),
                          error.usage.get("output_tokens", 0))
        state = "refused" if answer.refused else "done"
        error = "Claude declined this." if answer.refused else ""
        return Outcome(state, answer.text, answer.data, error,
                       "refused" if answer.refused else "",
                       answer.usage.get("input_tokens", 0),
                       answer.usage.get("output_tokens", 0),
                       answer.model or spec.model, answer.cost)

    return runner
