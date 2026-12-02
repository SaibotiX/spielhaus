# rooms/swarm/app/keeper/breaker.py — the breaker: the room runs without
# any limit of its own, and this is what protects the rest of the house
# from it.
#
# It is no throttle. As long as the server is well, the room takes what it
# asks for, and that is what the measuring phase wants to see. The breaker
# looks at the server as a whole and opens (the crawler and the prober are
# held) when the server itself is in trouble:
#   pressure   every task of the server stood still waiting for memory for
#              more than `pressure_open` percent of the last minute (the
#              kernel's own measure, /proc/pressure/memory "full"): the
#              machine is thrashing
#   headroom   free memory and free swap together fell below
#              `headroom_open` of all memory and swap: the next step is the
#              kernel ending processes, anybody's
#   disk       the data disk has less free than `disk_floor`: the house's
#              own disk guard stops the downloads soon after
# One sample proves little, so a reason must hold for `confirm` samples in
# a row. An open breaker stays open for at least `hold_seconds` and closes
# when every value is back beyond its closing mark (also `confirm` samples).
# The third opening within `latch_window` latches it: then only the operator
# closes it again (the page's button), because a room that trips three
# times a day does not fit the server as it is, and that is the finding.
#
# feed() takes one sample of measure/host.py and answers the events that
# followed from it; a value the sample lacks is not judged.

GIB = 1024 ** 3


class Limits:
    """The marks. The defaults are for a small server with swap."""

    def __init__(self, disk_floor=30 * GIB, pressure_open=10.0, pressure_close=2.0, headroom_open=0.12,
                 headroom_close=0.20, confirm=2, hold_seconds=600, latch_trips=3, latch_window=86400):
        self.disk_floor = disk_floor
        self.disk_close = disk_floor + 2 * GIB
        self.pressure_open = pressure_open
        self.pressure_close = pressure_close
        self.headroom_open = headroom_open
        self.headroom_close = headroom_close
        self.confirm = confirm
        self.hold_seconds = hold_seconds
        self.latch_trips = latch_trips
        self.latch_window = latch_window


def headroom(sample):
    """Free memory and swap as a share of all memory and swap, or None."""
    try:
        whole = sample["mem_total"] + sample.get("swap_total", 0)
        return (sample["mem_avail"] + sample.get("swap_free", 0)) / whole if whole > 0 else None
    except KeyError:
        return None


def reasons(sample, limits, closing=False):
    """The reasons this sample gives for an open breaker (for staying open
    when `closing`: the closing marks count then)."""
    found = []
    pressure = sample.get("psi_mem_full60")
    if pressure is not None and pressure >= (limits.pressure_close if closing else limits.pressure_open):
        found.append("pressure")
    room = headroom(sample)
    if room is not None and room < (limits.headroom_close if closing else limits.headroom_open):
        found.append("headroom")
    free = sample.get("disk_free")
    if free is not None and free < (limits.disk_close if closing else limits.disk_floor):
        found.append("disk")
    return found


class Breaker:
    CLOSED, OPEN, LATCHED = "closed", "open", "latched"

    def __init__(self, limits=None):
        self.limits = limits or Limits()
        self.state = self.CLOSED
        self.reason = ""
        self.since = 0.0
        self.trips = []                    # the times of the last openings
        self._streak = 0

    def allows(self):
        return self.state == self.CLOSED

    def feed(self, sample, now):
        """Judge one sample; answers [(event, {numbers})]."""
        events = []
        room = headroom(sample)
        numbers = {"pressure": sample.get("psi_mem_full60"), "headroom": None if room is None else round(room, 3),
                   "disk_free": sample.get("disk_free")}
        if self.state == self.CLOSED:
            found = reasons(sample, self.limits)
            self._streak = self._streak + 1 if found else 0
            if self._streak >= self.limits.confirm:
                self.state, self.reason, self.since, self._streak = self.OPEN, found[0], now, 0
                self.trips = [at for at in self.trips if now - at < self.limits.latch_window] + [now]
                events.append(("breaker_open", dict(numbers, reason=found[0], trips=len(self.trips))))
                if len(self.trips) >= self.limits.latch_trips:
                    self.state = self.LATCHED
                    events.append(("breaker_latch", {"trips": len(self.trips)}))
        elif self.state == self.OPEN:
            calm = not reasons(sample, self.limits, closing=True)
            self._streak = self._streak + 1 if calm else 0
            if self._streak >= self.limits.confirm and now - self.since >= self.limits.hold_seconds:
                events.append(("breaker_close", dict(numbers, reason=self.reason, seconds=int(now - self.since))))
                self.state, self.reason, self._streak = self.CLOSED, "", 0
        return events

    def release(self, now):
        """The operator closes a latched (or open) breaker; True when it was not closed."""
        if self.state == self.CLOSED:
            return False
        self.state, self.reason, self._streak, self.trips, self.since = self.CLOSED, "", 0, [], now
        return True

    def snapshot(self):
        return {"state": self.state, "reason": self.reason, "since": self.since, "trips": list(self.trips)}

    def restore(self, saved):
        """Take up a saved state (a restart must not forget a latch)."""
        if not isinstance(saved, dict) or saved.get("state") not in (self.CLOSED, self.OPEN, self.LATCHED):
            return
        self.state = saved["state"]
        self.reason = saved.get("reason") if isinstance(saved.get("reason"), str) else ""
        self.since = saved["since"] if isinstance(saved.get("since"), (int, float)) else 0.0
        self.trips = [at for at in saved.get("trips", []) if isinstance(at, (int, float))][-20:]
