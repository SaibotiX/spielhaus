# rooms/hub2/app/core/scheduler.py — the hub's tick thread and the
# watchdog check.
#
# One thread ticks every 60 seconds and runs the registered tick jobs in
# order (a feature registers its own in its start(app) with
# app.scheduler.register(name, job)). Each tick hands its jobs one Budget:
# at most 100 units of work or 120 seconds, the rest waits for the next
# tick, so one slow job cannot stall the thread. `last_tick` is what
# /hub/ping reports and what the main thread's watchdog checks; a dead
# thread or a tick older than five minutes ends the process so Docker's
# restart policy brings the room back. A job that fails five ticks in a
# row makes /hub/ping answer "ok": false (with 503) without ending the
# process: a restart cannot mend a broken database and would only loop.

import threading
import time

TICK_SECONDS = 60
STALL_SECONDS = 300
BUDGET_REQUESTS = 100
BUDGET_SECONDS = 120
FAILURES_UNHEALTHY = 5


def log_error_class(where, error):
    """One line with the error class only, never its message (a message
    may hold a title or a path)."""
    print("hub2: error in %s: %s" % (where, type(error).__name__), flush=True)


class Budget:
    """The work one tick may do."""

    def __init__(self, clock=time.monotonic, requests=BUDGET_REQUESTS,
                 seconds=BUDGET_SECONDS):
        self._clock = clock
        self._deadline = clock() + seconds
        self.requests_left = requests

    def spend(self, requests=1):
        """Take `requests` units; False when the budget is gone (the
        caller stops and resumes at the next tick)."""
        if self.exhausted() or self.requests_left < requests:
            return False
        self.requests_left -= requests
        return True

    def exhausted(self):
        return self.requests_left <= 0 or self._clock() >= self._deadline


class Scheduler:
    """The tick loop and its registered jobs."""

    def __init__(self, clock=time.monotonic, interval=TICK_SECONDS):
        self.clock = clock
        self.interval = interval
        self.last_tick = clock()
        self.jobs = []
        self.failures = {}            # job name -> consecutive failures
        self.thread = None
        self._stop = threading.Event()

    def register(self, name, job):
        """Add a tick job: `job(budget)` runs once per tick, in order."""
        if any(existing == name for existing, _job in self.jobs):
            raise ValueError("tick job %s registered twice" % name)
        self.jobs.append((name, job))

    def tick(self):
        budget = Budget(self.clock)
        for name, job in list(self.jobs):
            if budget.exhausted():
                break
            try:
                job(budget)
            except Exception as error:     # one job's failure ends no tick
                self.failures[name] = self.failures.get(name, 0) + 1
                log_error_class("tick job " + name, error)
            else:
                self.failures[name] = 0
        self.last_tick = self.clock()

    def failing_jobs(self):
        """The jobs that failed FAILURES_UNHEALTHY ticks in a row."""
        return sorted(name for name, count in self.failures.items()
                      if count >= FAILURES_UNHEALTHY)

    def healthy(self):
        """What /hub/ping reports as "ok"."""
        return not self.stalled() and not self.failing_jobs()

    def tick_age(self):
        return max(0, int(self.clock() - self.last_tick))

    def stalled(self):
        return self.clock() - self.last_tick > STALL_SECONDS

    def _run(self):
        self.tick()
        while not self._stop.wait(self.interval):
            self.tick()

    def start(self):
        self.thread = threading.Thread(target=self._run, name="scheduler",
                                       daemon=True)
        self.thread.start()
        return self.thread

    def stop(self):
        self._stop.set()


def watchdog_ok(scheduler):
    """False when the tick thread is dead or the last tick is older than
    five minutes."""
    thread = scheduler.thread
    if thread is None or not thread.is_alive():
        return False
    return not scheduler.stalled()
