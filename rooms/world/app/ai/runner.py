# rooms/world/app/ai/runner.py — puts a task's question to the AI and waits
# for the answer beside the game. Whoever asked gets an Asking back at once
# and looks at it whenever convenient: the answer is there, or not yet, or
# it will never come (`failed` says why). The game never waits on it.
#
# What was asked is kept only in memory and only until the answer is in; it
# is never written to disk and never logged. The log gets one line per
# question: the task's kind, how it ended and how long it took.

import threading
import time

from ai import door as doormod
from ai.tasks import BadAnswer

POLL_SECONDS = 0.6
RUNNING_AT_ONCE = 2


class Asking:
    """One question on its way. `answer` is the task's checked result once
    it is there; `failed` is a short code once it is clear that none will
    come (no_door, unreachable, busy, refused, slow, bad_answer, or the AI
    room's own code such as no_login); both None while it is under way."""

    def __init__(self):
        self.answer = None
        self.failed = None

    def pending(self):
        return self.answer is None and self.failed is None


class Runner:
    """`clock` and `sleep` can be replaced, so that a caller can run it
    without the real clock."""

    def __init__(self, door, clock=time.monotonic, sleep=time.sleep):
        self._door = door
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._running = 0

    def available(self):
        return self._door.there()

    def ask(self, task, *inputs):
        """Put `task`'s question (task.prompt(*inputs)); an Asking."""
        asking = Asking()
        with self._lock:
            if self._running >= RUNNING_AT_ONCE:
                asking.failed = "busy"
                return asking
            self._running += 1
        job = {"kind": task.KIND, "system": task.SYSTEM, "prompt": task.prompt(*inputs),
               "schema": task.SCHEMA, "model": task.MODEL, "effort": task.EFFORT}
        threading.Thread(target=self._run, args=(task, job, asking), name="world-ai",
                         daemon=True).start()
        return asking

    def _run(self, task, job, asking):
        started = self._clock()
        try:
            asking.answer = self._wait(task, job, started)
            ended = "done"
        except doormod.Unavailable as error:
            asking.failed = ended = error.code
        except BadAnswer:
            asking.failed = ended = "bad_answer"
        finally:
            with self._lock:
                self._running -= 1
        print("world: ai %s %s %.1f s" % (task.KIND, ended, self._clock() - started), flush=True)

    def _wait(self, task, job, started):
        job_id = self._door.post(job)
        while True:
            state = self._door.get(job_id)
            if state.get("state") == "done":
                return task.check(state.get("data"))
            if state.get("state") in ("failed", "refused"):
                code = state.get("error_code")
                raise doormod.Unavailable(code if isinstance(code, str) and code else "refused")
            if self._clock() - started > task.SECONDS:
                try:
                    self._door.cancel(job_id)
                except doormod.Unavailable:
                    pass                  # the job is no longer the room's to end
                raise doormod.Unavailable("slow")
            self._sleep(POLL_SECONDS)
