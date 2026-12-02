# rooms/vlc/app/engine/session.py — one film being played through VLC: the
# run of VLC, what it writes, and the pieces the page fetches.
#
# VLC writes the picture and the sound into two pipes as fast as it can. A
# thread for each pipe reads what arrives, gives every picture and piece of
# sound the film's own time (engine/timeline.py), and keeps them until the
# page asks. The page asks again and again ("pull"): each answer is
# whatever has become ready since the last one, cut into pieces its browser
# plays (engine/fmp4.py). An answer that got lost on the way is simply asked
# for again: the room keeps the last one until the next is asked for.
#
# VLC is faster than a film is watched, so it is held back: once more than
# HIGH bytes wait for the page, the run is frozen, and it goes on when the
# page has fetched them down to LOW. A page that stops asking (a closed
# tab) is noticed by whoever keeps the sessions (engine/sessions.py), which
# ends the run.
#
# A browser plays a film only where it holds both its picture and its
# sound. VLC passes a picture on far faster than it makes sound, and at a
# run's start it reads seconds of film before it holds itself to the
# slower of the two. So a picture is handed out only up to a little beyond
# the sound that has come (BESIDE): what a page is handed, it can play.
#
# A film that is passed on is counted while it runs. VLC cannot work out
# the order of decoding for the pictures of some films, and its wrapping
# then refuses some of their pictures. A Matroska film says itself where
# each of its pictures lies, so the room reads those moments off the film
# (their heads only) beside what VLC brings, and when VLC's pictures fall
# short the run fails as "lost": the page lets VLC convert that film
# instead, which loses none.
#
# One kind of run brings its sound without VLC. When VLC must draw a
# subtitle it has to read the film with its own reader, which loses most of
# an Opus sound (media/plans.py). The room then reads that sound from the
# film itself, piece by piece as it lies there, and hands it on untouched: a
# thread of its own walks the film from where the run begins, never far
# ahead of the pictures VLC has brought.

import os
import threading
import time

from engine import codecs, command, fmp4, process, timeline
from matroska import blocks, ebml, stream
from matroska.ebml import Bad

HIGH = 24 * 1024 * 1024
LOW = 8 * 1024 * 1024
ANSWER_MOST = 6 * 1024 * 1024        # bytes of film in one answer
SOUND_MOST = 2 * 1024 * 1024         # bytes of sound an answer may hold beside a picture that fills it
SPAN_LEAST = 0.4                     # seconds a piece holds at least, unless nothing more comes
START_LIMIT = 20.0                   # seconds a run may take to hand over its first byte
SOUND_ALLOWED = 10.0                 # seconds of picture after which a sound that has not come is given up,
MISSING_AFTER = 4.0                  # but never before the run's first track is this many seconds old
BESIDE = 1.5                         # seconds of film a picture is handed out beyond the sound that has come,
SOUND_STANDS = 2.0                   # unless no sound at all has come for this many seconds by the clock
OWN_AHEAD = 20.0                     # seconds the film's own sound is read beyond the pictures VLC has brought
COUNT_EVERY = 1.0                    # seconds of film between two counts of a passed-on film's pictures
COUNT_BEHIND = 1.0                   # seconds behind the newest picture that are counted (later ones may still come)
LOST_MOST = 2                        # pictures VLC may lack of the film's own before the run counts as losing them
PICTURE_ALLOWED = 45.0               # seconds of sound after which a picture that has not come is given up,
PICTURE_AFTER = 15.0                 # but never before the run's first track is this many seconds old
EARLY = 4                            # times HIGH that may wait before the page was told the tracks
GAP = 3.0                            # seconds after an answer in which the page still counts as fetching
STUCK = 20.0                         # seconds without a piece after which a run no longer counts as fetching
LOOK = 0.25                          # seconds between two looks of a pull that waits: some things turn with the clock alone
READ = 256 * 1024
PICTURE, SOUND = "v", "a"


class OutOfStep(Exception):
    """A pull that is neither the next one nor the last one again."""


class Lost(Exception):
    """VLC brings fewer pictures than the film holds."""


class Answer:
    """What one pull gets. parts: [(kind, bytes)], kind "v"/"a" for a
    track's opening piece and "V"/"A" for a piece of the film; state:
    "more", "ended" or "failed"; why: the failure's code; tracks: what the
    page needs before the first piece, on the answer that carries the
    opening pieces ({"v": mime, "a": mime, "first": seconds, "shift":
    seconds, "exact": bool}), else None."""

    def __init__(self, parts, state, why="", tracks=None):
        self.parts = parts
        self.state = state
        self.why = why
        self.tracks = tracks


class Session:
    """One run. build: the unpacked VLC; env: what the run is told; plan:
    command.Plan. `clock` can be replaced, which keeps a test off the
    clock; `spawn` makes the process (a test can hand in a stand-in)."""

    def __init__(self, ident, build, env, plan, clock=time.monotonic, spawn=process.Process):
        self.ident = ident
        self.plan = plan
        self.player = ""             # the page's player this run is for (engine/sessions.py)
        self._build = build
        self._env = env
        self._clock = clock
        self._spawn = spawn
        self._lock = threading.Lock()
        self._news = threading.Condition(self._lock)
        self._process = None
        self._pictures = timeline.Pictures(plan.start, plan.exact, plan.mode == command.COPY,
                                           leaky=plan.reader == "avformat", before=plan.before,
                                           held=command.held(plan))
        self._sound = None
        self._described = {}         # kind -> fmp4.Described
        self._av1 = False
        self._openers = []           # opening pieces not yet handed out
        self._waiting = {PICTURE: [], SOUND: []}     # samples not yet handed out
        self._bytes = 0              # bytes of film that wait for the page
        self._count = {PICTURE: 0, SOUND: 0}         # pieces written, per track
        self._expected = set()       # the tracks this run is to bring
        self._span = {}              # kind -> [first, last] moment received, on VLC's clock (ms)
        self._reach = {}             # kind -> the film's second up to which samples were kept
        self._sounded = None         # when sound was last kept
        self._film = None            # (the film opened once more, its index) for what the room reads itself
        self._own = None             # the moments of the film's own pictures still to come, and those read
        self._brought = []           # the film's seconds of the pictures VLC brought, not yet counted
        self._counted = None         # the film's second up to which the pictures were counted
        self._over = set()           # the tracks whose pipe has ended
        self._handed = False         # whether the page was told the tracks
        self._failure = ""
        self._number = 0             # the last pull answered
        self._answer = None
        self._born = clock()
        self._met = None             # when the run's first track became known
        self._seen = clock()
        self._pulls = 0              # pulls that wait for their answer at this moment
        self._asked = clock()        # when the last pull got its answer
        self._gave = clock()         # when film was last handed out (at first: when the run began)
        self._done = False           # the last answer (the film's end, or a failure) was handed out
        self._closed = False

    # -- the run ---------------------------------------------------------

    def start(self, film, drawn=None, own=None):
        """Start VLC on `film` (a file the room opened; closed here, VLC has
        its own hold on it by then). drawn: an open subtitle file VLC is to
        draw, when the plan names one by ("file", ...); own: (the film
        opened once more, its matroska index) when the plan says the room
        hands the film's own sound on itself (closed here in the end)."""
        plan = self.plan
        ends = {}
        keep = [film.fileno()]
        if drawn is not None:
            plan.drawn = ("file", drawn.fileno())
            keep.append(drawn.fileno())
        try:
            if plan.own is not None:
                self._describe_own(plan.own)
            for kind, wanted in ((PICTURE, plan.picture), (SOUND, plan.sound and plan.own is None)):
                if wanted:
                    ends[kind] = os.pipe()
                    self._expected.add(kind)
            words = command.words(self._build, plan, film.fileno(),
                                  ends[PICTURE][1] if PICTURE in ends else -1,
                                  ends[SOUND][1] if SOUND in ends else -1)
            self._process = self._spawn(words, self._env,
                                        keep=keep + [pair[1] for pair in ends.values()])
            self._process.start()
        except Exception:
            for pair in ends.values():
                os.close(pair[0])
                os.close(pair[1])
            if own is not None:
                own[0].close()
            raise
        finally:
            film.close()
            if drawn is not None:
                drawn.close()
        self._film = own
        for kind, (reading, writing) in ends.items():
            os.close(writing)        # only VLC writes; its end closes the pipe
            threading.Thread(target=self._read, args=(kind, reading), name="vlc-" + kind,
                             daemon=True).start()
        if plan.own is not None:
            threading.Thread(target=self._read_own, args=own, name="vlc-own", daemon=True).start()

    def _describe_own(self, track):
        """The film's own sound track is known before a byte of it is read."""
        found = codecs.kind_of(track.codec, track.private)
        described = fmp4.Described(found, codecs.OPUS_RATE, rate=codecs.OPUS_RATE, channels=found.channels)
        self._expected.add(SOUND)
        self._described[SOUND] = described
        self._openers.append((SOUND, fmp4.init(described)))
        self._sound = timeline.Own(codecs.OPUS_RATE)

    def _read_own(self, handle, index):
        """Read the film's own sound from where the run begins, and keep it
        beside the pictures: never more than OWN_AHEAD seconds beyond them,
        and no further than they go."""
        failure = ""
        try:
            file = ebml.File(handle, os.fstat(handle.fileno()).st_size)
            entry = index.entry_before(self.plan.start)
            for second, pieces, _ in blocks.pieces(file, index, self.plan.own, entry[1] if entry else None):
                with self._lock:
                    while not self._closed and PICTURE not in self._over \
                            and second - self._reach.get(PICTURE, self.plan.start) > OWN_AHEAD:
                        self._news.wait(0.5)
                    if self._closed or self._failure:
                        return
                    if PICTURE in self._over and second > self._reach.get(PICTURE, self.plan.start) + BESIDE:
                        break                    # the pictures have ended: so has the run
                    for piece in pieces:
                        lasts = codecs.opus_lasts(piece)
                        if lasts:
                            self._keep(SOUND, self._sound.add(second, lasts, piece))
                            second += lasts / codecs.OPUS_RATE
                    self._news.notify_all()
        except (Bad, OSError):
            failure = "bad"
        finally:
            with self._lock:
                if failure and not self._failure:
                    self._failure = failure
                self._finish(SOUND)
                self._news.notify_all()

    def _tally(self, shown):
        """A passed-on picture of the film's second `shown` has come: now
        and then, lay what VLC has brought beside what the film holds.
        Lost when VLC lacks pictures."""
        settled = self._pictures.settled
        if self._film is None or self.plan.mode != command.COPY or not settled.exact:
            return
        self._brought.append(shown)
        upto = max(self._brought) - COUNT_BEHIND
        first = settled.first / 1000.0
        if self._counted is None:
            self._counted = first
        if upto - self._counted < COUNT_EVERY:
            return
        if self._own is None:
            handle, index = self._film
            entry = index.entry_before(self.plan.start)
            file = ebml.File(handle, os.fstat(handle.fileno()).st_size)
            self._own = [blocks.moments(file, index, index.picture(), entry[1] if entry else None), []]
        coming, read = self._own
        try:
            while not read or max(read) < upto + COUNT_BEHIND:
                read.append(next(coming))
        except StopIteration:
            pass
        except (Bad, OSError):
            self._film = None                    # the film cannot be read here: nothing to count by
            return
        # a thousandth of a second either way is the rounding of the two clocks
        held = sum(1 for second in read if self._counted - 0.0005 <= second < upto - 0.0005)
        came = sum(1 for second in self._brought if self._counted - 0.0015 <= second < upto + 0.0005)
        if held - came > LOST_MOST:
            raise Lost()
        self._own[1] = [second for second in read if second >= upto - 0.0005]
        self._brought = [second for second in self._brought if second >= upto - 0.0015]
        self._counted = upto

    def _read(self, kind, pipe):
        reader = stream.Reader()
        failure = ""
        try:
            while True:
                data = os.read(pipe, READ)
                if not data:
                    break
                found = reader.feed(data)
                with self._lock:
                    if self._closed:
                        return
                    for item in found:
                        self._take(kind, item)
                    self._news.notify_all()
                    # before the page was told the tracks, more is let through: a film's
                    # sound can begin megabytes after its picture; and so it is while
                    # the sound has not caught up with the picture, which a held run
                    # never could
                    if self._bytes > (HIGH if self._handed and not self._sound_trails() else EARLY * HIGH):
                        self._process.freeze()
        except Bad:
            failure = "bad"
        except codecs.Unsupported:
            failure = "kind"
        except Lost:
            failure = "lost"
        except OSError:
            failure = "engine"
        finally:
            try:
                os.close(pipe)
            except OSError:
                pass
            with self._lock:
                if failure and not self._failure:
                    self._failure = failure
                self._finish(kind)
                self._news.notify_all()

    def _take(self, kind, item):
        """One thing a pipe brought: the track's description, or a block."""
        if isinstance(item, stream.Track):
            if kind not in self._expected:
                return                           # given up on: it came too late
            if self._met is None:
                self._met = self._clock()
            found = codecs.kind_of(item.codec, item.private)
            if found.video != (kind == PICTURE):
                raise codecs.Unsupported("track in the wrong pipe")
            if kind == PICTURE:
                described = fmp4.Described(found, timeline.PICTURE_SCALE, width=item.width,
                                           height=item.height, shape=item.shape)
                self._av1 = item.codec == codecs.AV1
            else:
                rate = int(item.rate) or 48000
                described = fmp4.Described(found, rate, rate=rate, channels=item.channels)
                self._sound = timeline.Sound(rate)
                if self._pictures.settled is not None:
                    self._keep(SOUND, self._sound.settle(self._pictures.settled))
            self._described[kind] = described
            self._openers.append((kind, fmp4.init(described)))
            return
        if kind not in self._expected:
            return                               # given up on: it came too late (its track was not taken either)
        if kind not in self._described:
            raise Bad("a block before its track")
        span = self._span.setdefault(kind, [item.time, item.time])
        if item.time - span[1] < timeline.LEAP:
            span[1] = max(span[1], item.time)
        else:
            span[0] = span[1] = item.time        # VLC's clock has begun only now
        if kind == PICTURE:
            if self._av1:
                item.key = codecs.av1_key(item.data)
            unsettled = self._pictures.settled is None
            self._keep(PICTURE, self._pictures.add(item))
            if unsettled and self._pictures.settled is not None and self._sound is not None:
                self._keep(SOUND, self._sound.settle(self._pictures.settled))
            if self._pictures.settled is not None:
                for shown in self._pictures.told():
                    self._tally(shown)
            return
        if span[0] == item.time or item.time - span[0] < 200:
            self._pictures.heard(span[0])        # when the sound began, for a picture that begins late
        self._keep(SOUND, self._sound.add(item))
        if self._sound.settled is None and PICTURE not in self._expected:
            alone = self._sound.alone(self.plan.start, self.plan.exact)
            if alone is not None:
                self._keep(SOUND, self._sound.settle(alone))

    def _finish(self, kind):
        """A pipe has ended: what its timeline still held is ready now."""
        if kind in self._over:
            return
        self._over.add(kind)
        if self._failure:
            return                               # a failed run hands nothing more over
        try:
            if kind == PICTURE:
                unsettled = self._pictures.settled is None
                self._keep(PICTURE, self._pictures.flush())
                if unsettled and self._pictures.settled is not None and self._sound is not None:
                    self._keep(SOUND, self._sound.settle(self._pictures.settled))
            elif self._sound is not None:
                self._keep(SOUND, self._sound.flush())
        except codecs.Unsupported:
            self._failure = "kind"               # a short film's pictures, found to be clumps only now

    def _keep(self, kind, samples):
        if not samples:
            return
        self._waiting[kind].extend(samples)
        self._bytes += sum(len(sample.data) for sample in samples)
        last = samples[-1]
        self._reach[kind] = (last.decode + last.lasts) / self._described[kind].scale - self._shift()
        if kind == SOUND:
            self._sounded = self._clock()

    def _shift(self):
        """Seconds every moment of this run is written later than the film's own."""
        return self._pictures.settled.shift / 1000.0 if self._pictures.settled is not None else 0.0

    def _sound_comes(self):
        """Whether the run's sound is still coming: it is expected, its pipe
        has not ended, and some of it came within the last SOUND_STANDS
        seconds by the clock (or the run has only just begun)."""
        if SOUND not in self._expected or SOUND in self._over:
            return False
        since = self._sounded if self._sounded is not None else (self._met or self._born)
        return self._clock() - since <= SOUND_STANDS

    def _sound_trails(self):
        """Whether the sound lies more than BESIDE seconds behind the
        picture that has come, while it is still coming."""
        if PICTURE not in self._reach or not self._sound_comes():
            return False
        return self._reach[PICTURE] - self._reach.get(SOUND, self.plan.start) > BESIDE

    # -- the page's side -------------------------------------------------

    def pull(self, number, wait):
        """The `number`-th answer (counted from 1), waiting up to `wait`
        seconds for something to hand out. The last answer may be asked for
        again; anything else out of turn is OutOfStep."""
        deadline = self._clock() + wait
        with self._lock:
            self._seen = self._clock()
            if number == self._number and self._answer is not None:
                return self._answer
            if number != self._number + 1:
                raise OutOfStep()
            self._pulls += 1
            try:
                while True:
                    answer = self._ready(force=False)
                    if answer is not None:
                        break
                    left = deadline - self._clock()
                    if left <= 0:
                        answer = self._ready(force=True) or Answer([], "more")
                        break
                    self._news.wait(min(left, LOOK))
            finally:
                self._pulls -= 1
                self._asked = self._clock()
            if answer.parts:
                self._gave = self._asked
            self._done = answer.state != "more"
            self._number, self._answer = number, answer
            if self._bytes < LOW and self._process is not None:
                self._process.thaw()
            return answer

    def busy(self):
        """Whether a page is fetching this run's film at this moment: it
        asks (or asked a moment ago) and the run hands film over. Such a
        run is not ended to make room for another one. A run whose page has
        enough for now is not busy, and neither is one that is asked but
        has handed over nothing for a long while, nor one that has handed
        over its film's end."""
        with self._lock:
            now = self._clock()
            asking = self._pulls > 0 or now - self._asked < GAP
            return not (self._closed or self._done) and asking and now - self._gave < STUCK

    def _ready(self, force):
        """The next Answer, or None when there is nothing worth one yet."""
        if not self._handed and not self._failure:
            self._give_up_on_the_missing()
        if self._failure:
            return Answer([], "failed", self._failure)
        over = self._expected <= self._over
        if not self._handed:
            # the first answer tells the tracks: wait until every one is known
            if not self._expected:
                return Answer([], "failed", "engine")
            if not all(kind in self._described for kind in self._expected):
                if over:
                    return Answer([], "failed", "engine")
                if self._clock() - self._born > START_LIMIT:
                    return Answer([], "failed", "slow")
                return None
            if PICTURE in self._expected:
                if self._pictures.settled is None and not over:
                    return None
            elif (self._sound is None or self._sound.settled is None) and not over:
                return None
        parts = list(self._openers)
        del self._openers[:]
        room = ANSWER_MOST
        for kind in (PICTURE, SOUND):
            waiting = self._waiting[kind]
            ready = self._beside_the_sound(waiting) if kind == PICTURE else len(waiting)
            if not ready:
                continue
            scale = self._described[kind].scale
            span = (waiting[ready - 1].decode - waiting[0].decode) / scale
            if span < SPAN_LEAST and kind not in self._over and not force:
                continue
            # The sound has an allowance of its own. VLC is often far ahead of
            # the page, and then the picture alone fills every answer: left
            # with what remains, the sound would come one piece an answer, and
            # a browser cannot play a picture whose sound has not arrived.
            most = room if kind == PICTURE else max(room, SOUND_MOST)
            taken, size = 0, 0
            while taken < ready and (size < most or taken == 0):
                size += len(waiting[taken].data)
                taken += 1
            samples = waiting[:taken]
            del waiting[:taken]
            self._bytes -= size
            room -= size
            self._count[kind] += 1
            parts.append((kind.upper(), fmp4.segment(self._described[kind], self._count[kind], samples)))
        ended = over and not self._waiting[PICTURE] and not self._waiting[SOUND]
        if not parts and not ended:
            return None
        tracks = None
        if not self._handed:
            if ended and not self._count[PICTURE] and not self._count[SOUND]:
                return Answer([], "failed", "engine")
            self._handed = True
            settled = self._pictures.settled if PICTURE in self._expected else \
                (self._sound.settled if self._sound is not None else None)
            tracks = {kind: described.mime for kind, described in self._described.items()}
            tracks.update(first=(settled.first / 1000.0) if settled else self.plan.start,
                          shift=(settled.shift / 1000.0) if settled else 0.0,
                          exact=bool(settled.exact) if settled else False)
        return Answer(parts, "ended" if ended else "more", tracks=tracks)

    def _beside_the_sound(self, waiting):
        """How many of the pictures that wait may be handed out: those up to
        BESIDE seconds beyond the sound that has come. All of them when the
        film has no sound or its sound is over, and also when no sound is
        coming for now (the film's sound has a hole, or begins late), or
        the run is held back at its utmost and nothing more could come. A
        film must not stand still for a sound that is not there."""
        if not waiting or not self._sound_comes() or self._bytes > EARLY * HIGH:
            return len(waiting)
        scale = self._described[PICTURE].scale
        shift = self._shift()
        reach = self._reach.get(SOUND, waiting[0].decode / scale - shift - BESIDE)
        limit = (reach + shift + BESIDE) * scale
        low, high = 0, len(waiting)
        while low < high:                        # the pictures wait in the order they are decoded
            middle = (low + high) // 2
            if waiting[middle].decode <= limit:
                low = middle + 1
            else:
                high = middle
        return low

    def _received(self, kind):
        """Seconds of film a pipe has brought."""
        span = self._span.get(kind)
        return (span[1] - span[0]) / 1000.0 if span else 0.0

    def _give_up_on_the_missing(self):
        """A track VLC does not bring (a sound it cannot decode, a picture
        it cannot pass on) must not keep the other waiting for ever. A
        track counts as missing when its own pipe ended without it, or when
        the other has brought so much that it will not come any more: and
        then only after some seconds by the clock, because VLC passes a
        picture on at a hundred times the speed it is watched, and ten
        seconds of picture are there before VLC has made its first piece of
        sound. That the other pipe ended says nothing: of a short film both
        pipes end within a moment, and which of them is read first is
        chance."""
        waited = self._clock() - self._met if self._met is not None else 0.0
        if PICTURE in self._described and SOUND in self._expected and SOUND not in self._described \
                and (SOUND in self._over or (waited > MISSING_AFTER and (
                    self._received(PICTURE) > SOUND_ALLOWED
                    or self._bytes > EARLY * HIGH))):         # the run is held back: nothing more can come
            self._expected.discard(SOUND)
        if SOUND in self._described and PICTURE in self._expected and PICTURE not in self._described \
                and (PICTURE in self._over or (waited > PICTURE_AFTER and self._received(SOUND) > PICTURE_ALLOWED)):
            self._failure = self._failure or "no_picture"

    def alive(self):
        """The page says it is still there, though it fetches nothing now."""
        with self._lock:
            self._seen = self._clock()

    def idle(self):
        """Seconds since the page last asked."""
        with self._lock:
            return self._clock() - self._seen

    def close(self):
        """End the run; nothing more is handed out."""
        with self._lock:
            self._closed = True
            if not self._failure:
                self._failure = "closed"
            self._waiting = {PICTURE: [], SOUND: []}
            self._bytes = 0
            self._news.notify_all()
        if self._process is not None:
            self._process.kill()
        if self._film is not None:
            try:
                self._film[0].close()            # whoever still reads it finds the run closed
            except OSError:
                pass
