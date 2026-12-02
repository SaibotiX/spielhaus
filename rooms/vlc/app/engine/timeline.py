# rooms/vlc/app/engine/timeline.py — the film's own time for everything VLC
# hands the room.
#
# VLC stamps what it writes with a clock of its own (the machine's time
# since it was switched on), the same clock for picture and sound, so the
# two fit together to the millisecond. A page needs the film's time: second
# 1200 must be second 1200 on its slider, under its subtitles and in what
# the room remembers. The difference between the two clocks is fixed for one
# run of VLC, and it is settled here, from what is known about where the run
# began:
#
#   The run begins at a picture a film can be entered at, and the caller
#   says when that is (`start`): for a Matroska film the room reads it from
#   the film's own index and sends VLC exactly there. Some films tell it
#   themselves: their first pictures arrive stamped with the film's own
#   time, before VLC's clock has begun (the reader that passes pictures on
#   lets them through so). Those are recognised by the leap that follows
#   them (LEAP) and fitted in among the others, and `start` is not needed.
#
#   When VLC converts the picture it sometimes leaves out what lies between
#   that entry and the moment that was asked for, and sometimes not (it
#   depends on the kind of picture). The sound tells which: it always
#   begins at the entry, so a picture that begins much later than the sound
#   began that much later in the film (`heard`).
#
#   A film that is not Matroska tells the room no entry, so `start` is only
#   the moment that was asked for. Two things VLC does with a film in MP4
#   or MOV (`before`: it enters such a film at the picture before that
#   moment) still tell where the run really begins:
#   - Passed on (and converted, for a picture VLC's decoder leaves nothing
#     out of), the run's first picture is a stray: the film's very first
#     one, which VLC had read before it went to the moment asked for. It
#     is stamped as far before the entry as the entry lies in the film. So
#     the stray is thrown away, and the distance says where the run begins.
#     Left in, it would stand in the page for as long as the film had run
#     until there, and a jump of more than a minute would be taken for the
#     film's own time, so the page would be told a moment hours away. (A
#     run that is started held has no stray, and so only believes where it
#     begins.)
#   - Converted with what lies before the asked moment left out, the first
#     picture lies a few pictures before that moment (EARLY), not at the
#     entry.
#
# A picture is not always shown in the order it is decoded (a film stores
# some pictures before the ones shown ahead of them). A browser wants both
# moments of every picture, VLC hands over only when it is shown. The
# moment of decoding is made here the usual way: the pictures' moments in
# rising order, dealt out in the order of arrival, moved back by as much as
# the film reorders (`lag`), so that no picture is shown before it is
# decoded.
#
# A film that is passed on is looked at once more here: when its pictures
# come further apart than any film shows them (CLUMP), VLC has handed
# several pictures over as one, and a browser would show one of each lot.
# Such a run is refused as a kind that cannot be passed on (Unsupported),
# and the page lets VLC convert the film instead.
#
# Sound comes in pieces of equal length; after the first one each follows
# the one before exactly, so that no rounding is ever heard.
#
# Sound the room reads from the film itself (engine/session.py says when)
# needs no clock fitted: its moments are the film's own. It is only moved
# by as much as the pictures were (`shift`), and begun at the run's first
# picture.

import heapq

from engine.codecs import Unsupported
from engine.fmp4 import Sample

LEAP = 60000                 # ms: nothing in a film lies this far from its neighbour
HEAD = 24                    # pictures of a film passed on that are looked at before the time is settled
HEAD_LEAKY = 3               # converted pictures looked at where the very first can carry the film's own time
AHEAD = 16                   # how many pictures a picture can be decoded ahead of its showing
CLUMP = 250                  # ms between the pictures of a film passed on from which on they count as clumps
LATE = 400                   # ms a picture may begin after the sound before that counts as left out
EARLY = 4                    # pictures before the moment asked for at which a converted MP4 film begins
STRAYS = 4                   # pictures at a run's head that can be strays from the film's beginning
STRAY_ALONE = 2000           # ms a converted run's first picture lies before the next to be a stray for sure
SOUND_LEADS = 50             # ms the sound of a run usually begins before its first picture
SOUND_FRAMES = (1024, 960, 2048, 1920)   # samples one piece of AAC sound can hold; the first is the usual
SOUND_LOOK = 8               # pieces of sound looked at before their length is believed
SOUND_DRIFT = 100            # ms a piece of sound may lie beside its place before the count is set anew
PICTURE_SCALE = 1000         # ticks a second: VLC's stamps are milliseconds


def _usual_step(times):
    """The usual distance between pictures shown one after the other."""
    ordered = sorted(times)
    steps = sorted(b - a for a, b in zip(ordered, ordered[1:]) if b > a)
    return steps[len(steps) // 2] if steps else 42


class Settled:
    """What a run's times are reckoned with, once known. clock: VLC's time
    minus the film's, in ms; first: the film's time of the first picture
    (or piece of sound), in ms; shift: ms every moment is written later, so
    that none lies before zero; exact: whether `first` is known and not
    only believed."""

    __slots__ = ("clock", "first", "shift", "exact")

    def __init__(self, clock, first, shift, exact):
        self.clock = clock
        self.first = first
        self.shift = shift
        self.exact = exact


class Pictures:
    """The pictures of one run, in the order they arrive. start: the film's
    time in seconds at which the run is believed to begin; exact: whether
    that is known; reordered: whether pictures can arrive ahead of their
    showing (a film passed on: its first pictures are looked at together,
    and some of them can carry the film's own time) or never do (one VLC
    converts: its first few settle the time); leaky: the run reads with
    VLC's second reader, whose first pictures can carry the film's own time
    while the rest carry VLC's clock, hours apart; before: the film is one
    VLC enters at the picture before the moment asked for (MP4, MOV), and
    `start` is that moment and no entry; held: the run was started held
    (engine/command.py): VLC then hands over no stray, and a picture that
    comes twice at its head is the entry itself."""

    def __init__(self, start, exact, reordered, leaky=False, before=False, held=False):
        self._start = int(round(start * 1000))
        self._exact = exact
        self._ahead = AHEAD if reordered else 1
        self._look = HEAD if reordered else HEAD_LEAKY
        self._converted = not reordered
        self._second = leaky         # read with VLC's second reader: early pictures carry the film's own time
        self._before = before        # VLC entered the film at the picture before the moment asked for
        self._held = held            # the run was started held: nothing of the film's beginning strays into it
        self._heard = None           # when the run's sound began, on VLC's clock
        self._head = []              # the first blocks, until the time is settled
        self._waiting = []           # [shown, key, data] not yet given a moment of decoding
        self._moments = []           # the moments of showing still to be dealt out (a heap)
        self._lag = 0
        self._last = None            # the sample that waits for its length
        self._decoded = -1
        self._told = []              # the film's seconds of the pictures placed since `told` was last asked
        self.settled = None

    def heard(self, moment):
        """The run's sound began at `moment` of VLC's clock (told before the
        pictures' time is settled, to be of use). A sound's first pieces
        can be stamped before VLC's clock began, as pictures can: a moment
        a leap later than the one told before takes its place."""
        if self._heard is None or moment - self._heard > LEAP:
            self._heard = moment

    def add(self, block):
        """Take one Block; answers the Samples that are complete now."""
        if self.settled is None:
            if not self._head and not block.key:
                return []            # a run begins with a picture that needs no other
            self._head.append(block)
            if len(self._head) < self._look:
                return []
            return self._settle()
        return self._place(block.time - self.settled.clock, block.key, block.data)

    def told(self):
        """The film's seconds of the pictures that were placed since this
        was last asked (those shown before the run's first one are not
        among them: they were left out)."""
        told, self._told = self._told, []
        return told

    def flush(self):
        """The run is over: the Samples still held."""
        out = self._settle() if self.settled is None and self._head else []
        while self._waiting:
            out += self._deal()
        if self._last is not None:
            self._last.lasts = self._last.lasts or 40    # a run of one picture
            out.append(self._last)
            self._last = None
        return out

    def _strays(self, head):
        """How many of the first pictures are strays from the film's
        beginning (0 when none), and how far before the run's real first
        picture the first of them is stamped, in ms."""
        times = [block.time for block in head]
        if self._converted:
            # pictures come as they are shown: a stray lies before the sound
            # began, or far before the next picture, or is the same picture
            if len(times) < 2:
                return 0, 0
            gap = times[1] - times[0]
            if gap == 0 or gap > STRAY_ALONE or (self._heard is not None and self._heard - times[0] > CLUMP
                                                 and gap > CLUMP):
                return 1, gap
            return 0, 0
        for count in range(1, min(STRAYS, len(times) - 1) + 1):
            if not head[count].key:
                continue             # the run's real first picture is one a film can be entered at
            rest = times[count:]
            if times[count] == times[0] or min(rest) - max(times[:count]) > max(CLUMP, 3 * _usual_step(rest)):
                return count, times[count] - times[0]
        return 0, 0

    def _settle(self):
        head, self._head = self._head, []
        exact = self._exact
        told = None                  # where the run begins, when its strays told
        entered = self._before and not self._second and not exact and self._start > 0
        if entered and not self._held:
            strays, gap = self._strays(head)
            if strays:
                # the stray is the film's first picture: the run begins as
                # far into the film as its first picture lies behind it
                head, told = head[strays:], gap
        times = [block.time for block in head]
        # (a leap after a stray was the stray's: nothing here carries the film's own time)
        leap = None if entered else next(
            (i for i in range(min(len(times), 8) - 1) if times[i + 1] - times[i] > LEAP), None)
        film = None
        if leap is None:
            first = self._start
            late = times[0] - self._heard if self._heard is not None else 0
            if told is not None:
                first, exact = told, True
            elif self._converted and late > LATE:
                if entered:
                    # the moment asked for is no entry: VLC went to the entry
                    # before it, left out what lies between, and began a few
                    # pictures before the moment
                    step = min([b - a for a, b in zip(times, times[1:]) if b > a] or [40])
                    first, exact = max(0, self._start - EARLY * step), True
                else:
                    # VLC left out the pictures between the entry and the
                    # moment asked for: the first one lies as much later than
                    # the entry as it came after the sound
                    first = self._start - SOUND_LEADS + late
            clock = times[0] - first
        else:
            # the pictures before the leap carry the film's own time
            early, late = times[:leap + 1], times[leap + 1:]
            first, exact = early[0], True
            step = _usual_step(late)
            base = min(late)
            clock = base - (first + step)
            for behind in range(1, 9):       # fit them into the gaps the others leave
                clock = base - (first + behind * step)
                if all(abs(moment + clock - other) >= step / 2 for moment in early for other in late):
                    break
            film = early + [moment - clock for moment in late]
        if film is None:
            film = [moment - clock for moment in times]
        if not self._converted and len(film) >= 8 and _usual_step(film) > CLUMP:
            raise Unsupported("pictures in clumps")
        # how far the film reorders: the most a picture's place in the row of
        # showing lies behind its own moment
        ordered = sorted(film)
        self._lag = max([0] + [ordered[i] - film[i] for i in range(len(film))])
        self.settled = Settled(clock, first, max(0, self._lag - first), exact)
        out = []
        for block, moment in zip(head, film):
            out += self._place(moment, block.key, block.data)
        return out

    def _place(self, shown, key, data):
        if shown < self.settled.first:
            return []                # shown before the run's first picture: it could not be decoded
        self._told.append(shown / 1000.0)
        self._waiting.append([shown, key, data])
        heapq.heappush(self._moments, shown)
        return self._deal() if len(self._waiting) > self._ahead else []

    def _deal(self):
        """Give the oldest waiting picture its moment of decoding."""
        shown, key, data = self._waiting.pop(0)
        moment = heapq.heappop(self._moments)
        if moment - self._lag > shown:
            self._lag = moment - shown           # the film reorders further than its first pictures told
        decode = max(moment - self._lag, self._decoded + 1)
        self._decoded = decode
        shift = self.settled.shift
        sample = Sample(decode + shift, max(shown, decode) + shift, 0, key, data)
        done, self._last = self._last, sample
        if done is None:
            return []
        done.lasts = sample.decode - done.decode
        sample.lasts = done.lasts    # until the next one says otherwise
        return [done]


class Sound:
    """The sound of one run, in pieces of equal length at `rate` samples a
    second (which is also the track's ticks a second). How many samples a
    piece holds is read off the first pieces' stamps (SOUND_FRAMES: AAC
    comes in 1024 nearly always), so nothing is placed before a few have
    come."""

    def __init__(self, rate):
        self._rate = int(rate) or 48000
        self._held = []              # blocks that wait for the time, or for the length, to be known
        self._frame = 0              # samples in one piece, once known
        self._next = None            # the tick the next piece begins at
        self._over = False
        self.settled = None

    def settle(self, settled):
        """The run's time is known (from its pictures, or for a run of sound
        alone from its first piece): what is held can be placed."""
        self.settled = settled
        return self._begin()

    def alone(self, start, exact):
        """A run without pictures: its first piece begins at `start`
        seconds of the film. Answers the Settled it makes, or None while no
        piece has come."""
        if not self._held:
            return None
        first = int(round(start * 1000))
        return Settled(self._held[0].time - first, first, 0, exact)

    def add(self, block):
        """Take one Block; answers the Samples that are complete now."""
        if self._frame:
            return self._place(block)
        self._held.append(block)
        return self._begin()

    def flush(self):
        """The run is over: what is still held, if its time is known."""
        self._over = True
        return self._begin()

    def _begin(self):
        """Place what is held once the time is settled and enough pieces
        have come to tell their length."""
        if self.settled is None or self._frame or not self._held:
            return []
        if len(self._held) < SOUND_LOOK and not self._over:
            return []
        times = [block.time for block in self._held]
        leap = next((i for i in range(min(len(times), 8) - 1) if times[i + 1] - times[i] > LEAP), None)
        if leap is not None:
            del self._held[:leap + 1]            # stamped before VLC's clock began: they belong nowhere
            times = times[leap + 1:]
        step = _usual_step(times) if len(times) > 2 else 0
        wanted = step * self._rate / 1000
        self._frame = min(SOUND_FRAMES, key=lambda frame: abs(frame - wanted)) if step else SOUND_FRAMES[0]
        held, self._held = self._held, []
        out = []
        for block in held:
            out += self._place(block)
        return out

    def _place(self, block):
        moment = block.time - self.settled.clock
        if moment + self._frame * 1000 / self._rate <= self.settled.first:
            return []                # sound from before the first picture
        tick = int(round((moment + self.settled.shift) * self._rate / 1000))
        if self._next is None or abs(tick - self._next) * 1000 > SOUND_DRIFT * self._rate:
            self._next = max(tick, 0)
        sample = Sample(self._next, self._next, self._frame, True, block.data)
        self._next += self._frame
        return [sample]


class Own:
    """Sound read from the film itself: every piece comes with the film's
    own second and its length in ticks of `rate` (the track's ticks a
    second). Nothing is placed before the pictures' time is settled, which
    says where the run begins and how far its moments were moved."""

    def __init__(self, rate):
        self._rate = int(rate)
        self._held = []              # pieces that wait for the pictures' time
        self._next = None            # the tick the next piece begins at
        self.settled = None

    def settle(self, settled):
        self.settled = settled
        held, self._held = self._held, []
        out = []
        for second, lasts, data in held:
            out += self._place(second, lasts, data)
        return out

    def add(self, second, lasts, data):
        """Take one piece; answers the Samples that are complete now."""
        if self.settled is None:
            self._held.append((second, lasts, data))
            return []
        return self._place(second, lasts, data)

    def flush(self):
        return []

    def _place(self, second, lasts, data):
        moment = second * 1000.0
        if moment + lasts * 1000.0 / self._rate <= self.settled.first:
            return []                # sound from before the first picture
        tick = int(round((moment + self.settled.shift) * self._rate / 1000.0))
        if self._next is None or abs(tick - self._next) * 1000 > SOUND_DRIFT * self._rate:
            self._next = max(tick, 0)            # the film's sound has a hole here (or begins)
        sample = Sample(self._next, self._next, lasts, True, data)
        self._next += lasts
        return [sample]
