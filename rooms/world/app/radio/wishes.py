# rooms/world/app/radio/wishes.py — a wish for the radio: the listener types
# what they would like to hear, and the room sees to it without asking back.
#
# A wish goes three steps, in a thread of its own beside the radio:
#   asking    Claude gets the wish and the list of the house's music and
#             chooses what to play (ai/tasks/music_wish.py). Its choice is
#             numbers of that list, which this module turns back into songs.
#   fetching  When Claude named albums the house lacks and the butler can
#             be asked (radio/butler.py), each is looked up in the Music
#             room's database and wanted there. The Music room then finds,
#             downloads and files it by itself; the wish looks now and then
#             where it stands and takes the songs that arrive in the house.
#   done      or failed, with a sentence that says why.
# The page asks after a wish whenever it likes and plays what it has so far.
#
# A wish lives in memory only and is forgotten an hour after it ended. What
# the listener typed is handed to Claude and kept nowhere; neither it, nor a
# name, nor an answer reaches the log: one line per wish with counts.

import secrets
import threading
import time

from ai.tasks import music_wish
from core import web
from radio import butler as butlermod

LIVE = 8                     # wishes under way at a time (one that fetches is, for long)
KEEP_SECONDS = 3600          # a wish that ended is remembered this long
SONGS_MOST = 500             # songs one wish plays
ASK_EVERY = 0.1              # seconds between two looks at the question to Claude
FOLLOW_EVERY = 30.0          # seconds between two looks at what is being fetched
FOLLOW_SECONDS = 2700        # how long a wish follows what it had fetched
ADD_TRIES = 3                # times an album is wanted while the room's database is slow

AI_OFF = "The AI is switched off in the phone's settings, so the radio takes no wishes."
NO_AI = "The AI room cannot be reached right now, so the radio takes no wishes."
OPEN = "Say what you would like to hear. The AI chooses from the music of the house"
OPEN_FETCH = OPEN + " and has the butler fetch what the house lacks."
OPEN_NO_FETCH = OPEN + ". Music the house lacks cannot be fetched right now."
EMPTY = "Say what you would like to hear, in a few words."
BUSY = "The radio is still busy with your last wishes. Wait for one of them."
GONE = "This wish is over: it was long ago, or the room was restarted."
BROKEN = "Something went wrong with this wish; the error was logged."
STILL_COMING = ("What has not arrived yet is still being fetched; it will stand among the "
                "music of the house.")
AI_FAILED = {
    "slow": "The AI took too long. Try the wish again.",
    "busy": "The AI room is busy. Try the wish again in a minute.",
    "no_login": "The AI room is not logged in to Claude.",
    "no_claude": "The AI room has no Claude Code yet.",
}
AI_FAILED_OTHER = "The AI could not be asked. Try the wish again later."
# what the listener is told about an album, by where it stands
FETCH_SAYS = {
    "coming": "“%s” by %s is being fetched.",
    "arrived": "“%s” by %s has arrived.",
    "partly": "“%s” by %s has arrived in part.",
    "unknown": "“%s” by %s is not in the Music room's database under that name.",
    "failed": "“%s” by %s could not be fetched.",
    "unreachable": "“%s” by %s could not be asked for: the butler does not answer.",
    "refused": "“%s” by %s was not asked for: the butler takes no more wishes for now.",
}
# the Music room's words for an album that is still on its way
COMING = ("downloading", "importing", "queued", "paused", "waiting", "grabbed", "getting_info",
          "searching", "wanted", "stuck")
SLOW = ("loading", "no_database")       # the room's database has not answered yet: want again


class Refused(Exception):
    """The wish cannot be taken: `status`, a `code` and a `sentence` for
    the listener."""

    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence


class _Wish:
    def __init__(self, started):
        self.id = secrets.token_hex(8)
        self.state = "asking"
        self.line = ""               # what Claude says it chose
        self.sentence = ""           # what the room adds
        self.songs = []              # ids, in the order to play
        self.fetches = []            # {"title", "by", "state", "room", "album", "mbid", "tries"}
        self.known = set()           # the ids of the house's songs when the fetching began
        self.others = []             # songs that came in meanwhile under another artist's name
        self.started = started
        self.ended = None
        self.dropped = threading.Event()


def _fold(text):
    """A name as it is compared: its letters and digits alone."""
    return "".join(char for char in str(text or "").casefold() if char.isalnum())


def pick(rows, artist, album):
    """The row of the Music room's database that is the album asked for, or
    None: the one with this title by this artist; else one by this artist
    whose title holds the title asked for, or is held by it; else the first
    one by this artist (the database knows the album under another name).
    Never an album of another artist that only shares the title."""
    artist, album = _fold(artist), _fold(album)
    mine = [row for row in rows if isinstance(row, dict) and row.get("kind") == "album"
            and isinstance(row.get("album"), str)
            and artist and _fold(row.get("by")) and (artist in _fold(row.get("by"))
                                                     or _fold(row.get("by")) in artist)]
    for fits in (lambda title: title == album,
                 lambda title: bool(title) and (title in album or album in title),
                 lambda title: True):
        for row in mine:
            if fits(_fold(row.get("title"))):
                return row
    return None


class Wishes:
    """library, runner and butler are the radio's music, the room's way to
    Claude and to the butler; allowed() says whether the AI may be used.
    `clock`, `every` (the seconds between two looks at a fetch) and `spawn`
    (what runs a wish beside the radio) can be replaced by a caller."""

    def __init__(self, library, runner, butler, allowed, clock=time.monotonic,
                 every=FOLLOW_EVERY, spawn=None):
        self._library = library
        self._runner = runner
        self._butler = butler
        self._allowed = allowed
        self._clock = clock
        self._every = every
        self._spawn = spawn or (lambda run, *args: threading.Thread(
            target=run, args=args, name="world-wish", daemon=True).start())
        self._lock = threading.Lock()
        self._wishes = {}

    def about(self):
        """Whether a wish can be made right now, for the page: {"open",
        "sentence"}."""
        if not self._allowed():
            return {"open": False, "sentence": AI_OFF}
        if not self._runner.available():
            return {"open": False, "sentence": NO_AI}
        return {"open": True, "sentence": OPEN_FETCH if self._butler.there() else OPEN_NO_FETCH}

    def sweep(self):
        with self._lock:
            now = self._clock()
            for wish_id in [key for key, wish in self._wishes.items() if wish.ended is not None
                            and (wish.dropped.is_set() or now - wish.ended > KEEP_SECONDS)]:
                del self._wishes[wish_id]

    def _view(self, wish):
        return {"id": wish.id, "state": wish.state, "line": wish.line, "sentence": wish.sentence,
                "songs": list(wish.songs),
                "fetches": [{"state": fetch["state"],
                             "sentence": FETCH_SAYS[fetch["state"]] % (fetch["title"], fetch["by"])}
                            for fetch in list(wish.fetches)]}

    def start(self, text):
        """Take a wish; answers it as it stands (asking)."""
        text = " ".join(text.split())[:music_wish.WISH_MAX]
        if not text or not all(char.isprintable() for char in text):
            raise Refused(400, "bad_request", EMPTY)
        about = self.about()
        if not about["open"]:
            raise Refused(409 if not self._allowed() else 503, "no_wishes", about["sentence"])
        self.sweep()
        with self._lock:
            if sum(1 for wish in self._wishes.values() if wish.ended is None) >= LIVE:
                raise Refused(409, "busy", BUSY)
            wish = _Wish(self._clock())
            self._wishes[wish.id] = wish
        self._spawn(self._run, wish, text)
        return self._view(wish)

    def _get(self, wish_id):
        wish = self._wishes.get(wish_id)
        if wish is None or wish.dropped.is_set():
            raise Refused(404, "no_wish", GONE)
        return wish

    def get(self, wish_id):
        """The wish as it stands: {"id", "state": asking|fetching|done|
        failed, "line", "sentence", "songs": [ids], "fetches": [{"state",
        "sentence"}]}."""
        return self._view(self._get(wish_id))

    def drop(self, wish_id):
        """Stop following a wish. What the Music room already fetches for it
        goes on there: the radio can ask for music, not take it back."""
        self._get(wish_id).dropped.set()

    # -- a wish's own thread --------------------------------------------------------

    def _run(self, wish, text):
        try:
            self._choose(wish, text)
            if wish.state == "fetching":
                self._follow(wish)
        except Exception as error:  # a wish must end, whatever went wrong
            web.log_error_class(error)
            wish.state, wish.sentence = "failed", BROKEN
        wish.ended = self._clock()
        print("world: radio wish %s songs=%d albums=%d %.0f s" % (
            wish.state, len(wish.songs), len(wish.fetches), wish.ended - wish.started), flush=True)

    def _choose(self, wish, text):
        self._library.look(now=True)
        songs = self._library.songs()
        lines, entries = music_wish.listing(songs)
        can_fetch = self._butler.there()
        asking = self._runner.ask(music_wish, text, lines, can_fetch)
        while asking.pending():
            if wish.dropped.wait(ASK_EVERY):
                wish.state = "done"
                return
        if asking.failed is not None:
            wish.state = "failed"
            wish.sentence = AI_FAILED.get(asking.failed, AI_FAILED_OTHER)
            return
        answer = asking.answer
        chosen = []
        for number in answer["play"]:
            if number <= len(entries):
                chosen.extend(song for song in entries[number - 1] if song not in chosen)
        if answer["play"] and not chosen:      # numbers the list does not have
            wish.state, wish.sentence = "failed", AI_FAILED_OTHER
            return
        wish.songs = chosen[:SONGS_MOST]
        wish.line = answer["line"]
        wanted = answer["fetch"] if can_fetch else []
        if not wanted:
            wish.state = "done"
            return
        wish.known = {song.id for song in songs}
        wish.state = "fetching"
        for want in wanted:
            wish.fetches.append(self._want(want["artist"], want["album"]))

    def _want(self, artist, album):
        """Look an album up in the Music room's database and want it there."""
        fetch = {"title": album, "by": artist, "state": "coming", "room": "", "album": None,
                 "mbid": "", "tries": 1}
        try:
            found = self._butler.call("music.find", {"q": "%s %s" % (artist, album), "kind": "album"})
            rows = found.get("found")
            row = pick(rows if isinstance(rows, list) else [], artist, album)
            if row is None:
                # no_database: the room could not ask its database at all
                fetch["state"] = "failed" if found.get("state") in SLOW else "unknown"
                return fetch
            fetch.update(title=str(row.get("title") or album)[:120], by=str(row.get("by") or artist)[:120],
                         mbid=row["album"])
            self._take(fetch, self._butler.call("music.add", {"album": row["album"]}))
        except butlermod.Unavailable as error:
            fetch["state"] = "unreachable" if error.code in ("no_door", "unreachable") else "refused"
        return fetch

    @staticmethod
    def _take(fetch, view):
        """Note where the Music room says an album stands."""
        room = view.get("state")
        if type(view.get("album")) is int:
            fetch["album"] = view["album"]
        fetch["room"] = room
        if room == "have":
            fetch["state"] = "arrived"
        elif room == "partly":
            fetch["state"] = "partly"
        elif room in COMING or (room in SLOW and fetch["tries"] < ADD_TRIES):
            fetch["state"] = "coming"
        else:
            fetch["state"] = "failed"

    def _look(self, fetch):
        """One look at an album that is on its way. While the room's
        database was slow, the album is wanted once more: that is safe to
        repeat, and only then does the room search for it."""
        try:
            if fetch["room"] in SLOW:
                fetch["tries"] += 1
                self._take(fetch, self._butler.call("music.add", {"album": fetch["album"] or fetch["mbid"]}))
            elif fetch["album"] is not None:
                self._take(fetch, self._butler.call("music.status", {"album": fetch["album"]}))
            else:
                fetch["state"] = "failed"
        except butlermod.Unavailable:
            pass                          # asked again at the next look

    def _arrivals(self, wish):
        """Take the songs that came into the house since the fetching began:
        those under the name of an artist that was asked for. What came in
        under another name waits (others)."""
        self._library.look(now=True)
        asked = {_fold(fetch["by"]) for fetch in wish.fetches} - {""}
        for song in self._library.songs():
            if song.id in wish.known:
                continue
            wish.known.add(song.id)
            if _fold(song.artist) in asked:
                wish.songs.append(song.id)
            else:
                wish.others.append(song.id)

    def _follow(self, wish):
        """Look now and then at what is being fetched, until everything has
        arrived or failed, the wish is dropped, or its time is over."""
        had = len(wish.songs)
        over = self._clock() + FOLLOW_SECONDS
        while any(fetch["state"] == "coming" for fetch in wish.fetches) and self._clock() < over:
            if wish.dropped.wait(self._every):
                break
            for fetch in wish.fetches:
                if fetch["state"] == "coming":
                    self._look(fetch)
            self._arrivals(wish)
        self._arrivals(wish)
        arrived = any(fetch["state"] in ("arrived", "partly") for fetch in wish.fetches)
        if arrived and len(wish.songs) == had:
            # the room filed it under a name of its own: what came in meanwhile is it
            wish.songs.extend(wish.others)
        del wish.songs[SONGS_MOST:]
        if any(fetch["state"] == "coming" for fetch in wish.fetches):
            wish.sentence = STILL_COMING
        wish.state = "done"
