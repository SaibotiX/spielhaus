# rooms/swarm/app/keeper/keeper.py — the keeper's loop: every few seconds it
# looks at the newest measurements and decides whether the crawler may run.
#
# In this order, and the first that applies decides:
#   a generation is ending         -> hold (rotating), and its next step is taken
#   the breaker is open            -> hold (breaker): the server is in trouble
#   the operator holds the crawl   -> hold (operator)
#   the baseline is not over       -> hold (baseline): the house is measured
#                                     without the room first, so that there
#                                     is a "before" to compare with
#   the database does not answer   -> hold (database): nobody could watch
#                                     the cap
#   else                           -> run
# The decision is written to the valve (valve.py) at every turn, with the
# time: a crawler whose valve is older than 90 seconds stops by itself, so a
# keeper that hangs or dies ends the crawl. The prober is paused while the
# breaker is open or a generation ends; it goes on while only the crawl is
# held, so the index that is there keeps being checked.
#
# The operator's four buttons end here: start (end the baseline now), hold and
# run, release (close a latched breaker), rotate (end this generation now).

import threading

from db import pg
from db import schema
from keeper import valve

TICK_SECONDS = 5.0
GIB = 1024 ** 3


class Keeper:
    def __init__(self, state, events, breaker, rotation, scheduler, recorder, pool, ctl_dir, cap_bytes,
                 now, sleep, log):
        self.state = state
        self.events = events
        self.breaker = breaker
        self.rotation = rotation
        self.scheduler = scheduler
        self.recorder = recorder
        self.pool = pool
        self.ctl_dir = ctl_dir
        self.cap_bytes = cap_bytes
        self.now = now
        self.sleep = sleep
        self.log = log
        self.lock = threading.RLock()
        self.schema_ok = False
        self.schema_missing = []
        self.decision = ("hold", "starting")
        self._fed = 0.0
        self._rotate_wanted = False

    # --- the operator's buttons ----------------------------------------------------
    def operator(self, word):
        """start | hold | run | release | rotate; True when it changed something."""
        with self.lock:
            now = self.now()
            if word == "start" and self.state.phase == "baseline":
                self.state.phase, self.state.baseline_until = "crawl", int(now)
                self.events.add("operator_start", now)
            elif word == "hold" and not self.state.operator_hold:
                self.state.operator_hold = True
                self.events.add("operator_hold", now)
            elif word == "run" and self.state.operator_hold:
                self.state.operator_hold = False
                self.events.add("operator_run", now)
            elif word == "release" and self.breaker.release(now):
                self.state.breaker = self.breaker.snapshot()
                self.events.add("operator_release", now)
            elif word == "rotate" and self.state.rotation is None:
                self._rotate_wanted = True
                self.events.add("operator_rotate", now, generation=self.state.generation)
            else:
                return False
            self.state.save()
            return True

    # --- one turn ---------------------------------------------------------------------
    def decide(self, database_up):
        if self.state.rotation is not None:
            return "hold", "rotating"
        if not self.breaker.allows():
            return "hold", "breaker"
        if self.state.operator_hold:
            return "hold", "operator"
        if self.state.phase == "baseline":
            return "hold", "baseline"
        if not database_up:
            return "hold", "database"
        return "run", "crawl"

    def tick(self):
        with self.lock:
            now = self.now()
            sample = self.recorder.latest or {}
            fresh = now - sample.get("t", 0) < 4 * self.recorder.seconds
            if fresh and sample["t"] != self._fed:
                self._fed = sample["t"]
                for kind, numbers in self.breaker.feed(sample, now):
                    self.events.add(kind, now, **numbers)
                    self.state.breaker = self.breaker.snapshot()
                    self.state.save()
            if self.state.phase == "baseline" and now >= self.state.baseline_until:
                self.state.phase = "crawl"
                self.state.save()
                self.events.add("phase", now, phase="crawl")
            database_up = fresh and "db_bytes" in sample
            if database_up and not self.schema_ok:
                self._make_schema(now)
            size = sample.get("db_bytes", 0) + sample.get("wal_bytes", 0)
            if self.state.rotation is None and database_up:
                if self._rotate_wanted:
                    self.rotation.begin("operator", sample)
                elif size > self.cap_bytes:
                    self.events.add("cap_reached", now, db_bytes=sample.get("db_bytes", 0),
                                    wal_bytes=sample.get("wal_bytes", 0), cap=self.cap_bytes)
                    self.rotation.begin("cap", sample)
            self._rotate_wanted = False
            self.decision = self.decide(database_up)
            valve.write(self.ctl_dir, self.decision[0], self.decision[1], now)
            self.scheduler.paused = (self.state.rotation is not None or not self.breaker.allows()
                                     or not self.schema_ok)
            rotating = self.state.rotation is not None
        if rotating:
            self._rotate(sample)

    def _rotate(self, sample):
        """One step of an ending generation, outside the lock: a step can
        take minutes, and the page must stay answerable meanwhile."""
        try:
            if self.rotation.step(sample.get("disk_free")):
                with self.lock:
                    self.schema_ok = False
                    self.scheduler.reset()
        except (pg.PgError, pg.PgGone, OSError) as error:
            self.log("rotation step failed: %s" % type(error).__name__)
            self.sleep(10.0)

    def _make_schema(self, now):
        try:
            with self.pool.conn() as conn:
                if not schema.index_ready(conn):
                    return
                missing = schema.missing_columns(conn)
                if missing:
                    if missing != self.schema_missing:
                        self.schema_missing = missing
                        self.events.add("schema_differs", now, columns=len(missing))
                        self.log("the index lacks %d column(s) the room reads; no check is written" % len(missing))
                    return
                schema.ensure(conn)
                self.schema_ok, self.schema_missing = True, []
                self.events.add("schema_made", now, generation=self.state.generation)
        except (pg.PgError, pg.PgGone):
            return

    def run_forever(self):
        while True:
            try:
                self.tick()
            except Exception as error:  # the loop must go on; logged by class
                self.log("keeper error %s" % type(error).__name__)
            self.sleep(TICK_SECONDS)
