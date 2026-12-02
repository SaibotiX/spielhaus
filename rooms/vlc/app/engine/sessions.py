# rooms/vlc/app/engine/sessions.py — every film that is being played through
# VLC at this moment, and the limits on them.
#
# A run of VLC costs memory and, when it converts a picture, most of the
# machine's processor. The room is made for a server with few cores and
# little memory, so only a few runs may go at once (MOST), and only one of
# them may convert a picture (CONVERTING).
#
# A player (the part of a page that plays; it names itself by a random
# number of its own making) has one run at a time: its next run ends the one
# before, whatever that one was doing. Between players the rule is that
# nobody's film is taken away while it is being fetched. When a limit is
# reached, the run that makes room is one whose page has enough for now: the
# one that asked longest ago. Its page is told so at its next pull
# ("closed") and begins a run of its own again when it needs more. When
# every run in the way is being fetched at this moment, the new one is
# refused (Full) and its page asks again shortly: a page stops fetching
# once it has enough ahead, so the turn comes. A run whose page stopped
# asking altogether (a closed tab, a phone that fell asleep) is ended after
# IDLE seconds.

import secrets
import threading
import time

from engine import command
from engine import session as sessionmod

MOST = 3
CONVERTING = 1
IDLE = 75.0                  # seconds without a pull before a run is ended


class Full(Exception):
    """No run may be ended to make room at this moment. converting: it is
    the one place for converting a picture that is taken."""

    def __init__(self, converting):
        super().__init__("full")
        self.converting = converting


class Sessions:
    """The runs. build, env: what every run gets; `make` builds a Session
    (a test can hand in a stand-in)."""

    def __init__(self, build, env, clock=time.monotonic, make=sessionmod.Session):
        self._build = build
        self._env = env
        self._clock = clock
        self._make = make
        self._lock = threading.Lock()
        self._runs = {}              # ident -> Session

    def begin(self, plan, film, drawn=None, player="", own=None):
        """Start a run for `plan` on the open `film` (and the open subtitle
        file `drawn`), for the page's `player`; the Session. own: (the film
        opened once more, its index) for a run in which the room reads the
        film itself (engine/session.py). The player's run before this one is ended. Full when a
        limit is reached and no run may make room; the files are closed
        then."""
        ident = secrets.token_hex(16)
        run = self._make(ident, self._build, self._env, plan, clock=self._clock)
        run.player = player
        full = None
        with self._lock:
            ended = [old for old in self._runs.values() if player and old.player == player]
            for old in ended:
                del self._runs[old.ident]
            try:
                ended += self._make_room(plan.mode == command.CONVERT)
                self._runs[ident] = run
            except Full as error:
                full = error
        for old in ended:
            old.close()
        if full is not None:
            film.close()
            if drawn is not None:
                drawn.close()
            if own is not None:
                own[0].close()
            raise full
        try:
            run.start(film, drawn, own) if own is not None else run.start(film, drawn)
        except Exception:
            self.end(ident)
            raise
        return run

    def _make_room(self, converting):
        """Take out the runs that must go for one more; the caller ends
        them. Full, and nothing taken out, when one would have to go whose
        film is being fetched."""
        ended = []

        def one_of(among, for_converting):
            resting = [run for run in among if not run.busy()]
            if not resting:
                raise Full(for_converting)
            return max(resting, key=lambda run: run.idle())

        runs = list(self._runs.values())
        if converting:
            taken = [run for run in runs if run.plan.mode == command.CONVERT]
            while len(taken) >= CONVERTING:
                gone = one_of(taken, True)
                taken.remove(gone)
                runs.remove(gone)
                ended.append(gone)
        while len(runs) >= MOST:
            gone = one_of(runs, False)
            runs.remove(gone)
            ended.append(gone)
        for run in ended:
            self._runs.pop(run.ident, None)
        return ended

    def get(self, ident):
        with self._lock:
            return self._runs.get(ident)

    def end(self, ident):
        with self._lock:
            run = self._runs.pop(ident, None)
        if run is not None:
            run.close()
        return run is not None

    def sweep(self):
        """End the runs nobody asks for any more; how many went."""
        with self._lock:
            gone = [run for run in self._runs.values() if run.idle() > IDLE]
            for run in gone:
                self._runs.pop(run.ident, None)
        for run in gone:
            run.close()
        return len(gone)

    def count(self):
        with self._lock:
            return len(self._runs)

    def close(self):
        with self._lock:
            runs, self._runs = list(self._runs.values()), {}
        for run in runs:
            run.close()
