# rooms/butler/app/rooms/tubeparts.py — what the tube errands share: a
# failed fetch's cause in the house's words, the downloader's text cut
# before its own advice, the time of an entry, one entry as an errand
# shows it (with the place of its file as the Files room names it), the
# pace that keeps the room from asking the site too fast, and what the
# butler remembers about the room between two calls. Helpers only: no
# errand lives here.
#
# The downloader (yt-dlp) ends a refusal with advice the house never takes
# (sign in, pass a browser's login, report the issue to its makers, run its
# own update): that part is cut off, so Claude reads the house's way
# instead. The house never signs in anywhere; when the site refuses the
# VPN exit, the house hops to another one.
#
# The memory (Memory) is kept in the butler's own head only and a restart
# forgets it: what is known about a site's wall (rooms/tubewall.py: when a
# failure on it was first noticed and when a site last refused a send
# outright, counted per site), under which addresses the room lists what
# was added, how often an address was tried again within two
# hours (fetched again, or added anew), what was cancelled, which
# downloads a wait without addresses follows, and which addresses each
# fetch of the tally is about (an add's, a retry's, a wait's), so that a
# wait over another combination of them can count for it. Nothing of it is
# written anywhere.

import datetime
import posixpath
import re
import threading

from core import client as clientmod
from core import shape
from core.opkit import Refused
from rooms import arrcare, tubewall
from rooms import tubenames as names
from rooms.tubewall import holds, minutes, site
from rooms.tubewords import (BLOCKED, LEFT, NO_NAME_SERVICE,
                             NO_SUCH_NAME, NO_WORDS, OTHER, READER, RETRIES,
                             SILENT, UNAVAILABLE, WALL)

ROOM = "tube"
LIBRARY = "tube"        # the room's folder as the Files room names it
PARTS = ("queue", "pending", "done")
PACE = 10.0             # seconds between two requests that make the room read a page
HOUR = tubewall.HOUR
PROBLEM_CAP = 240
PATH_CAP = 400          # as long as a path of the Files room may be
SPELL = 2 * HOUR        # ... within this long, as the tally keeps what a fetch spent
INSIST = tubewall.INSIST
REMEMBERED = 400
TOO_LATE = 1e21         # no timestamp is this large (nanoseconds of the year 33000)

SENTENCES = {"wall": WALL, "no_name_service": NO_NAME_SERVICE,
             "no_such_name": NO_SUCH_NAME,
             "unavailable": UNAVAILABLE, "blocked": BLOCKED, "reader": READER}
# fetching such a one again cannot help (a blocked one: not through this exit)
HOPELESS = ("unavailable", "blocked", "reader")

# In the order they are tried: a refused exit first, as the house's probe
# reads it (rooms/tube/probe.sh). "Sign in to confirm your age" is a video
# behind a sign-in, not a refused exit, so it is no wall.
_CAUSES = (
    ("wall", re.compile(r"sign in to confirm(?! your age)|not a bot|"
                        r"http error 429|too many requests", re.I)),
    # the name service answered "no such name": asked before the words that
    # leave open whether it answered at all
    ("no_such_name", re.compile(r"name or service not known|name does not "
                                r"resolve|nxdomain|no such host is known", re.I)),
    ("no_name_service", re.compile(r"could not resolve host|failed to resolve|"
                                   r"temporary failure in name resolution",
                                   re.I)),
    # The page itself is not there (404, 410): asking again gets the same
    # answer, so its what_now names no retry that would spend a try for
    # nothing. A 404 for a piece of a download that had begun is another
    # matter.
    ("unavailable", re.compile(r"video unavailable|private video|"
                               r"has been removed|no video formats found|"
                               r"not available in your country|"
                               r"unable to download (?:webpage|json metadata|"
                               r"api page)[^\n]{0,80}http error 4(?:04|10)", re.I)),
    # a site that lets no VPN or data-center address in: the downloader says
    # so itself, and ends with its makers' "report this issue" all the same,
    # so this is asked before the reader
    ("blocked", re.compile(r"your ip(?: address)? (?:may be|is|has been|was) "
                           r"blocked|data ?cent(?:er|re) ip|vpn/proxy", re.I)),
    # the downloader's reader for the site failed: its makers' words for that
    ("reader", re.compile(r"unable to extract|please report this issue|"
                          r"unsupported url|no suitable extractor", re.I)),
)

# The downloader's advice starts here; a sentence that names a browser's
# login is cut from its start as well.
_ADVICE = re.compile(r"\buse\s+--|\b(?:also\s+)?see\s+https?://|"
                     r"[;,.]?\s*please report this issue|"
                     r"\bconfirm you are on the latest version", re.I)
_LOGIN_WORD = re.compile(r"cookie", re.I)
_SENTENCE_END = re.compile(r"[.!?;:]\s")


def cause(text):
    """(cause, the house's sentence) for a problem text; (None, None) when
    it is none of those the house has a name for."""
    if not isinstance(text, str):
        return None, None
    for name, pattern in _CAUSES:
        if pattern.search(text):
            return name, SENTENCES[name]
    return None, None


def cut(text, cap=PROBLEM_CAP):
    """The downloader's text as one clean line, cut before its own advice
    and without any address in it (an address can carry a key); None for
    nothing. A login inside an address goes first and leaves no word:
    what takes an address out ends it at a blank, and both a password and
    the mask's own "(a login)" can hold one, and the host and the path
    behind it would stay otherwise."""
    if not isinstance(text, str):
        return None
    found = _ADVICE.search(text)
    if found:
        text = text[:found.start()]
    found = _LOGIN_WORD.search(text)
    if found:
        ends = [end.end() for end in _SENTENCE_END.finditer(text, 0, found.start())]
        text = text[:ends[-1]] if ends else ""
    return arrcare.no_address(names.unkeyed(text.strip(), word=""), cap) or None


def said(entry):
    """What the room says went wrong with a failed entry."""
    return entry.get("msg") or entry.get("error")


def problem(text):
    """{"problem", "cause", "what_now"} for a failed entry's text. The
    room puts the downloader's warnings before the error itself, one per
    line: the error, the last line, is what is shown. A failure the room
    has no words for (its downloader ended without a message) says that,
    with a what_now of its own: "problem" is never missing."""
    name, sentence = cause(text)
    shown = None
    if isinstance(text, str):
        lines = [line for line in text.splitlines() if line.strip()]
        shown = cut(lines[-1]) if lines else None
    shown = shown or cut(text)
    return {"problem": shown or NO_WORDS, "cause": name or "other",
            "what_now": sentence or (OTHER if shown else SILENT)}


def refusal(text):
    """The Refused for a room's refusal text: the house's sentence for a
    known cause, else the room's own words, cut."""
    name, sentence = cause(text)
    if name == "reader":                # no try is counted for what cannot be read
        return Refused(name, sentence + " No try was counted for this "
                       "address.", 502)
    if name:
        return Refused(name, sentence, 503)
    words = cut(text)
    return Refused("room_refused", "The tube room refused that"
                   + (": " + words if words else "."), 502)


def seconds(value):
    """An entry's timestamp as seconds since 1970 (the room writes
    nanoseconds; milli- and microseconds and seconds are taken too), or
    None for anything that is no time: no number, not a number (NaN), a
    number without end or one too large to be nanoseconds of any year."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        value = shape.whole(value)
    if value is None or not 0 < value < TOO_LATE:   # false for NaN as well
        return None
    number = float(value)
    while number > 1e11:        # past the year 5000 in seconds: a finer unit
        number /= 1000.0
    return number


def newest_first(entries):
    return sorted(entries, key=lambda entry: seconds(entry.get("timestamp")) or 0,
                  reverse=True)


def by_url(entries):
    """url -> the first entry of that address."""
    found = {}
    for entry in entries:
        url = entry.get("url")
        if isinstance(url, str):
            found.setdefault(url, entry)
    return found


def is_wall(entry):
    return entry.get("status") == "error" and cause(said(entry))[0] == "wall"


class Memory:
    """What the butler remembers about the tube room between two calls."""

    def __init__(self):
        self.lock = threading.Lock()
        self.wall = tubewall.Walls()    # the sites that refused the house's exit
        self.names = {}         # an address as given -> the addresses the room lists for it
        self.tried = {}         # an address -> [retries, adds, when last]
        self.cancelled = {}     # the addresses tube.cancel ended
        self.everything = None  # what a wait without addresses follows
        self.begun = {}         # a fetch's key in the tally -> the addresses it was begun for


def memory(app):
    return app.client("tube-memory", Memory)


def _keep(table, name, value):
    """table[name] = value, the oldest entries dropped beyond the cap."""
    table.pop(name, None)
    table[name] = value
    while len(table) > REMEMBERED:
        del table[next(iter(table))]


def note_walls(app, done):
    """Remember the wall failures in `done` (the room's list of what has
    ended), each under its address and time (rooms/tubewall.py)."""
    kept, now = memory(app), app.clock()
    failures = [("%s|%s" % (entry.get("url"), entry.get("timestamp")),
                 seconds(entry.get("timestamp")))
                for entry in done if is_wall(entry)]
    with kept.lock:
        tubewall.note(kept.wall, now, failures)


def walls(app, urls=None):
    """{site: for how many seconds its wall still counts as fresh} (a
    download from there failed on it, or the site refused a send with it,
    within the last hour), for the sites of `urls` only when they are
    given; a wall whose site is not known ("") counts for every address.
    Empty when nothing is held back. Read the room's lists first
    (history())."""
    kept, now = memory(app), app.clock()
    with kept.lock:
        fresh = tubewall.fresh(kept.wall, now)
    if urls is None:
        return fresh
    asked = {site(url) for url in urls}
    return {place: left for place, left in fresh.items()
            if not place or place in asked}


def insist(app):
    """A send is about to go out although the wall is fresh ("anyway");
    refused when such sends ended on the wall again and again."""
    kept, now = memory(app), app.clock()
    with kept.lock:
        tubewall.insist(kept.wall, now)


def walled(app, url):
    """The site of `url` refused a send with its wall: it is held back
    for an hour from now."""
    kept, now = memory(app), app.clock()
    with kept.lock:
        tubewall.strike(kept.wall, now, url)


def learn(app, url, listed):
    """The room lists what was added as `url` under the addresses `listed`."""
    kept = memory(app)
    with kept.lock:
        _keep(kept.names, url, list(listed)[:REMEMBERED])


def listed_as(app, url):
    kept = memory(app)
    with kept.lock:
        return list(kept.names.get(url) or ())


def tries(app, url, retried=0, added=0):
    """(how often `url` was tried again within the last two hours, how
    often it was added in that time), after counting `retried` and
    `added`. A retry is a try, and so is every add after the first: ending
    a download and adding it anew does not start the count over."""
    kept, now = memory(app), app.clock()
    with kept.lock:
        row = kept.tried.get(url)
        if row is None or now - row[2] >= SPELL:
            row = [0, 0, now]
        if retried or added:
            row = [row[0] + retried, row[1] + added, now]
            _keep(kept.tried, url, row)
        return row[0] + max(0, row[1] - 1), row[1]


def free_at(app, url):
    """When `url` may be tried again after its tries were spent: two
    hours after its last try, as a time in UTC; None when nothing is
    counted against it."""
    kept, now = memory(app), app.clock()
    with kept.lock:
        row = kept.tried.get(url)
    return when(row[2] + SPELL) if row is not None and now - row[2] < SPELL else None


def spent(app, url, adding=False):
    """True when `url` may not be tried once more: RETRIES tries are
    behind it (`adding`: and an add would be one more)."""
    count, added = tries(app, url)
    return count >= RETRIES and (not adding or added >= 1)


def began(app, name, urls=None):
    """The fetch `name` of the tally is about `urls` (an add began it, a
    retry acted on it, a wait followed it): remembered here, in the
    butler's head only (the tally itself knows no address). Without `urls`
    it is forgotten."""
    kept = memory(app)
    with kept.lock:
        if urls is None:
            kept.begun.pop(name, None)
        else:
            _keep(kept.begun, name, list(urls))


def begun(app):
    """key -> addresses of every fetch of the room, as far as remembered."""
    kept = memory(app)
    with kept.lock:
        return {name: list(urls) for name, urls in kept.begun.items()}


def cancelled(app, url, now=False):
    """True when tube.cancel ended `url`; `now` says it just did."""
    kept = memory(app)
    with kept.lock:
        if now:
            _keep(kept.cancelled, url, True)
        return url in kept.cancelled


def wanted(app, url):
    """`url` was added: it is no longer a cancelled one, and the add is
    counted."""
    kept = memory(app)
    with kept.lock:
        kept.cancelled.pop(url, None)
    tries(app, url, added=1)


class Pace:
    """When the room was last made to read a page (app.clock() seconds),
    shared by every call of the butler: a loop of single adds is paced
    too. The lock makes calls that come at once take their turns."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = None


def paced(app, send):
    """send() at least PACE seconds after the last paced request ended."""
    pace = app.client("tube-pace", Pace)
    with pace.lock:
        if pace.last is not None:
            left = pace.last + PACE - app.clock()
            if left > 0:
                app.sleep(left)
        try:
            return send()
        finally:
            pace.last = app.clock()


def client(app):
    return app.client(ROOM, lambda: clientmod.Client(app, ROOM))


def history(app):
    """The room's three lists (what downloads, what waits for a start,
    what ended); the wall failures among them are remembered."""
    found = clientmod.as_dict(client(app).get("/history"))
    lists = {name: clientmod.as_list(found.get(name)) for name in PARTS}
    note_walls(app, lists["done"])
    return lists


def eta(left):
    number = shape.whole(left)
    if number is None or number < 0:
        return None
    if number < 3600:
        return "%d min" % max(1, int(round(number / 60.0)))
    return "%d h" % int(round(number / 3600.0))


def when(value):
    """Seconds since 1970 as a time in UTC, None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        stamp = datetime.datetime.fromtimestamp(value, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return stamp.strftime("%Y-%m-%dT%H:%MZ")


def _piece(part):
    """True for one folder or file name the Files room would take."""
    return (bool(part) and part not in (".", "..") and not part.startswith(".")
            and "\\" not in part
            and not any(ord(char) < 32 or 127 <= ord(char) < 160 for char in part))


def place(entry):
    """Where a finished entry's file is, as the Files room names it
    ("tube/<folder>/<file>"), exactly as the room wrote it; None when the
    room's words do not give a plain path inside its own folder."""
    folder, name = entry.get("folder") or "", entry.get("filename")
    if not isinstance(folder, str) or not isinstance(name, str) or not name:
        return None
    if folder.startswith("/") or name.startswith("/"):
        return None
    pieces = [part for part in folder.split("/") if part] + name.split("/")
    if not all(_piece(part) for part in pieces):
        return None
    path = "/".join([LIBRARY] + pieces)
    return path if len(path) <= PATH_CAP else None


# An address with a login in it ("user:password@host") can stand in the
# room's lists when it was typed on the Tube page: the butler's own door
# takes none (rooms/tubesend.py). No errand shows that login: neither the
# row's url nor its title nor the downloader's words, which name the
# address it failed at (rooms/tubenames.py has the mask, and the handle
# such a row is named by).
unkeyed = names.unkeyed


def row(entry, on_way=False):
    """One entry of the room's lists as an errand shows it. `on_way` says
    the entry is still in the room's line: there "finished" is said of the
    file the room has just fetched, not of the entry (the next file of an
    address that brings several follows, or the room's last steps), so it
    is shown as "finishing" and has no path yet. A row with "url_note"
    shows another url than the entry's own: whoever shows the row gives it
    the entry's handle (rooms/tubenames.py: handled)."""
    status = shape.clean(entry.get("status"), 20)
    if on_way and status == "finished":
        status = "finishing"
    filename = entry.get("filename")
    name = None
    if isinstance(filename, str) and filename.strip():
        name = posixpath.basename(filename.replace("\\", "/").rstrip("/"))
    address = entry.get("url")
    login = names.login(address)
    view = {"title": names.title(entry.get("title"), address),
            "url": names.shown(address),
            "url_note": None if address is None or names.plain(address) else names.ODD,
            "state": status, "percent": None,
            "eta": eta(entry.get("eta")),
            "file": shape.clean(name, 200), "path": None, "kind": None,
            "starts": None}
    percent = entry.get("percent")
    if (isinstance(percent, (int, float)) and not isinstance(percent, bool)
            and percent == percent):
        view["percent"] = int(max(0, min(100, percent)))
    if status == "finished":
        view["path"] = place(entry)
        size = entry.get("size")        # of the file the entry names, as the room weighed it
        if type(size) is int and size > 0:
            view["size"], view["bytes"] = shape.size(size), size
    if entry.get("download_type") == "audio":
        view["kind"] = "audio"
    if status == "scheduled":
        view["starts"] = when(entry.get("live_release_timestamp"))
    if status == "error":
        view.update(problem(names.without(said(entry), login)))
        view["tried_at"] = when(seconds(entry.get("timestamp")))    # this try of it
    return {key: value for key, value in view.items() if value is not None}
