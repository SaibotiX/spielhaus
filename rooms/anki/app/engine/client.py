# rooms/anki/app/engine/client.py — the engine as the room's routes use it:
# a call with a name and arguments, answered with a result or a refusal
# (app/bridge/kit.py names the calls); a long call (a sync, an import) run
# as a job that the page asks after; and the watch that starts the engine
# and starts it again when it ended.
#
# One long job runs at a time. While it runs, a call that needs the
# collection is not left hanging behind it: it is refused at once as "busy",
# and the page shows how far the job is instead. A `quick` call is one the
# engine answers at once whatever else it does (how far a job is, stop it).

import secrets
import threading
import time

from bridge import frames
from engine import process as processmod

HELLO_SECONDS = 120              # the engine's start: opening a large collection
CALL_SECONDS = 120
RESTART_FIRST, RESTART_MOST = 2, 60
JOBS_KEPT = 30


class EngineError(Exception):
    """A call that was refused or failed: a code and one sentence."""

    def __init__(self, code, sentence):
        super().__init__(code)
        self.code = code
        self.sentence = sentence


class Job:
    """One long call: running, done (with its result) or failed."""

    def __init__(self, what):
        self.id = secrets.token_hex(8)
        self.what = what
        self.state = "running"
        self.result = None
        self.error = None
        self.started = time.time()

    def view(self):
        out = {"id": self.id, "what": self.what, "state": self.state}
        if self.state == "done":
            out["result"] = self.result
        elif self.state == "failed":
            out["error"] = self.error.code
            out["sentence"] = self.error.sentence
        return out


class _Waiting:
    def __init__(self):
        self.done = threading.Event()
        self.message = None


class Engine:
    """The engine's process and the talk with it."""

    def __init__(self, build, app_dir, data_dir, endpoint="", lang="en", tz=""):
        self.build = build
        self._app_dir = app_dir
        self._data_dir = data_dir
        self._settings = (endpoint, lang, tz)
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._sock = None
        self._process = None
        self._waiting = {}
        self._number = 0
        self._jobs = {}
        self._running = None             # the job in hand
        self._closing = False
        self.state = "missing"           # missing, starting, ready, failed, stopped
        self.version = ""
        self.failure = None              # why the collection is not open
        self._ready = threading.Event()
        self.on_done = None              # called with each job that ended

    # --- the process ------------------------------------------------------

    def start(self):
        """Start the engine and the watch that keeps it running."""
        threading.Thread(target=self._watch, name="anki-engine", daemon=True).start()

    def _watch(self):
        pause = RESTART_FIRST
        while not self._closing:
            if not self.build.installed():
                self.state = "missing"
                time.sleep(15)
                continue
            self.state = "starting"
            began = time.time()
            try:
                env = processmod.environment(self.build, self._data_dir, *self._settings)
                self._process = processmod.Process(self.build, self._app_dir, env, self._data_dir)
                self._sock = self._process.start()
                self._read()
            except OSError:
                pass
            self._ended()
            if self._closing:
                break
            print("anki: the engine ended; starting it again", flush=True)
            pause = RESTART_FIRST if time.time() - began > 300 else min(pause * 2, RESTART_MOST)
            time.sleep(pause)

    def _read(self):
        sock = self._sock
        while True:
            try:
                message = frames.receive(sock)
            except frames.Closed:
                return
            if message.get("hello"):
                self.version = str(message.get("version", ""))[:40]
                self.failure = message.get("error")
                self.state = "ready"
                self._ready.set()
                print("anki: the engine is ready (Anki %s)%s" % (
                    self.version, "" if message.get("ready") else "; the collection is not open"),
                    flush=True)
                continue
            waiting = self._waiting.pop(message.get("id"), None)
            if waiting is not None:
                waiting.message = message
                waiting.done.set()

    def _ended(self):
        """The engine is gone: every call still waiting fails."""
        self._ready.clear()
        if self.state != "missing":
            self.state = "stopped" if self._closing else "failed"
        with self._lock:
            waiting, self._waiting = self._waiting, {}
        for one in waiting.values():
            one.done.set()
        if self._sock is not None:
            self._sock.close()
        if self._process is not None:
            self._process.kill()

    def lines(self):
        """The engine's last lines on standard error (for the page only)."""
        return list(self._process.lines) if self._process is not None else []

    def close(self, seconds=20):
        """Ask the engine to close the collection and end; kill it when it
        does not within `seconds`."""
        self._closing = True
        if self.state == "ready":
            try:
                self._ask("engine.close", {}, seconds)
            except EngineError:
                pass
        if self._process is not None and not self._process.wait(5):
            self._process.kill()

    # --- calls ------------------------------------------------------------

    def _ask(self, op, args, seconds):
        if self.state != "ready" and not self._ready.wait(1 if self.state == "missing" else 20):
            if self.state == "missing":
                raise EngineError("missing", "Anki itself was not handed in to the room yet.")
            raise EngineError("engine_down", "Anki's engine is not running right now; "
                              "it is being started again.")
        waiting = _Waiting()
        with self._lock:
            self._number += 1
            number = self._number
            self._waiting[number] = waiting
        try:
            frames.send(self._sock, self._send_lock, {"id": number, "op": op, "args": args})
        except (frames.Closed, ValueError, OSError, AttributeError):
            self._waiting.pop(number, None)
            raise EngineError("engine_down", "Anki's engine is not running right now.")
        if not waiting.done.wait(seconds):
            self._waiting.pop(number, None)
            raise EngineError("slow", "Anki's engine took too long to answer.")
        message = waiting.message
        if message is None:
            raise EngineError("engine_down", "Anki's engine ended before it answered.")
        if not message.get("ok"):
            error = message.get("error") or {}
            raise EngineError(str(error.get("code", "engine")),
                              str(error.get("sentence", "The engine failed.")))
        return message.get("result") or {}

    def call(self, op, args=None, quick=False, seconds=CALL_SECONDS):
        """One call and its result; EngineError when refused. Not `quick`
        and a job is running: refused at once as busy."""
        running = self._running
        if not quick and running is not None:
            raise EngineError("busy", "The collection is busy (%s)." % running.what)
        return self._ask(op, args or {}, seconds)

    # --- jobs -------------------------------------------------------------

    def begin(self, op, args, what):
        """Start a long call as a job; EngineError busy when one runs."""
        with self._lock:
            if self._running is not None:
                raise EngineError("busy", "The collection is busy (%s)." % self._running.what)
            job = Job(what)
            self._running = job
            self._jobs[job.id] = job
            for old in sorted(self._jobs.values(), key=lambda one: one.started)[:-JOBS_KEPT]:
                del self._jobs[old.id]
        threading.Thread(target=self._run, args=(job, op, args), name="anki-job",
                         daemon=True).start()
        return job

    def _run(self, job, op, args):
        try:
            job.result = self._ask(op, args, None)
            job.state = "done"
        except EngineError as error:
            job.error = error
            job.state = "failed"
        finally:
            with self._lock:
                self._running = None
        if self.on_done is not None:
            self.on_done(job)

    def running(self):
        """The job in hand, or None."""
        return self._running

    def job(self, ident):
        """A job as the page is told it, with how far it is while it runs;
        None when there is no such job (any more)."""
        job = self._jobs.get(ident)
        if job is None:
            return None
        view = job.view()
        if job.state == "running":
            try:
                view["progress"] = self._ask("engine.progress", {}, 5)
            except EngineError:
                view["progress"] = {"kind": "none"}
        return view
