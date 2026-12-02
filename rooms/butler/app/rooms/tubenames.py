# rooms/butler/app/rooms/tubenames.py — an address of the tube room's own
# lists as an errand shows it, and as an errand is given it back. Helpers
# only: no errand lives here, and nothing is asked of the room.
#
# The room lists whatever was typed on its page and whatever a site's page
# led to. Such an address can hold a login ("user:password@host", or a
# token in the user's place), be longer than a row shows, or hold a blank
# or a quote, which no errand takes. What follows from that:
#   the mask    No errand shows a login (unkeyed). In an address everything
#               between the scheme's "//" (or the start) and the last "@"
#               before the first "/", "?" or "#" goes, the user's name with
#               it: an address reader takes the last "@", a password can
#               hold a blank, and a token in the user's place is a secret
#               as well. In a free text (a title) the same holds behind
#               every "://". The login of an entry's address is also taken
#               out of the entry's title and of the downloader's words
#               (without), and the downloader's words lose it without a
#               word in its place, so that the address it stood in goes
#               whole (rooms/tubeparts.py: cut). The mask reads a text
#               once, so a long run of letters and dots costs no more
#               than its length.
#   typed raw   A password typed as it is can hold a "/", "?" or "#", which
#               ends the host for an address reader. So what stands where
#               the host should be and has a colon in it is a login up to
#               the text's last "@" ("user:pass/word@host", and "user:
#               12/word@host" as well: a name and digits read like a host
#               with its port, and nothing tells the two apart). Only a
#               number address or "localhost" before the colon is a host
#               for sure. And a login that is there ends at the text's
#               last "@" too when one stands behind the host ("user:
#               p@ss/word@host"). So "video.example:8443/x@y" is shown as
#               "(a login)@y" and "user:pass@host/@channel" as "(a
#               login)@channel": less is shown rather than more, and the
#               row has a handle like every row not shown as it is.
#   in a query  An address inside another one's query can be written in
#               %-codes ("u=https%3A%2F%2Fuser%3Apass%40host"): the codes
#               of ":", "/", "?", "#", "&" and "@" are read as those signs
#               behind a coded "://", and "%40" ends a login everywhere.
#               A value of a query or a fragment that reads "user:pass@"
#               is a login without a scheme; a time ("t=1:30@x") is none.
#               In a free text a query is looked for only where an address
#               stands (from a "://" to the next blank): "Rock&Roll:Live@
#               Hall" is a title.
#   the reach   The mask reads as far as login() does (READ) and the text
#               is cut to what a row shows after that. A login whose end
#               cannot be seen in that reach is hidden from its start to
#               the end: less is shown rather than more (every early way
#               out of the search for the "@" minds that the text was cut,
#               so a long password with a "/" or an "@" in it stays hidden).
#   what stays  Shapes no address reader takes for a login and that cannot
#               be told from an address without one: a token without a
#               colon that holds a "/" or "?" ("tok/x@host" reads like
#               "site/@channel"), a login without a scheme in a query
#               whose password holds one of the signs that end a value,
#               and in a free text a login without "://" before it (the
#               entry's own is taken out by without). The wide "@" of
#               other scripts is read as an "@".
#   cut short   A title can be its entry's address, cut by the room before
#               the login's "@": nothing is left that the mask could go
#               by. So the start of the entry's own login that a text ends
#               in goes as well (without), wherever the cut fell.
#   the handle  A row whose address cannot be given back as it is shown
#               (cut, masked, or not of the shape the door takes) carries
#               a handle (core/handles.py), and the errands that name an
#               entry take it in place of the address (behind). So every
#               listed entry can be waited for and taken out, whatever
#               stands in its address.

import bisect
import re

from core import handles, shape
from core.opkit import Refused
from rooms import clientparts

ROOM = "tube"
URL_CAP = 2000          # as long as an address an errand is given may be
SHOWN = 300             # as long as a row shows an address
AHEAD = 300             # how far past the longest address the mask reads
READ = URL_CAP + AHEAD  # ... which is as far as login() reads one
KEPT = 8000             # the longest address a handle is kept for
QUOTES = "\"'`"
LOGIN = "(a login)"
ODD = ("No errand takes this row's \"url\" as it is shown: the address is "
       "longer than a row shows, or it holds a login (which no errand "
       "shows), a blank or a quote. The row's \"handle\" stands for it: give "
       "that as the url to the errand that takes this row's url. A handle "
       "lasts half an hour; the list it came from gives a fresh one.")
UNNAMED = ("This row's address is longer than the butler keeps one (%d "
           "characters), so no errand can name this row. The user takes it "
           "out on the Tube page." % KEPT)
_END = re.compile(r"[/?#]")             # where the part of an address that names its host ends
# ... and where it ends behind a "://" in %-codes: such an address is a value
# of a query, which an "&" ends as well
_END_CODED = re.compile(r"[/?#&]|%(?:2[Ff]|3[Ff]|23|26)")
_HEAD = re.compile(r"(?:[A-Za-z][A-Za-z0-9+.-]{0,30}:)?[/\\]*")     # a scheme and its slashes
_SEP = re.compile(r"(?::|%3[Aa])(?:[/\\]|%2[Ff]|%5[Cc]){2,}")     # "://", also in %-codes
# where a login ends: the sign, its %-code, and the wide and the small one of
# other scripts (no address reader takes those, a hand that types does)
_AT = re.compile(r"@|%40|[\uff20\ufe6b]")
_SIGNS = ("@", "%40", "\uff20", "\ufe6b")   # ... each of them, for without()
_TAIL = " \t\r\n\u00a0\u2026."         # what a text that was cut short can end in
_DOOR = re.compile(r"(?:[/\\]|%2[Ff]|%5[Cc]){2}$")      # ... and where a login begins in it
_COLON = re.compile(r":|%3[Aa]")
# what is a host for sure, with its port or without: no user is called so
_PLACE = re.compile(r"(?:\[[0-9A-Fa-f:.]+\]|\d{1,3}(?:\.\d{1,3}){3}|localhost)(?::\d*)?",
                    re.I)
_VALUE = re.compile(r"[?&=#]([^/?#&=\s]+)")                        # a value of a query, a fragment
_TIME = re.compile(r"\d{1,2}(?::\d{2}){1,2}")                     # a time of day in one
_BLANK = re.compile(r"\s")
# ... and one that begins with a scheme and its "://" in %-codes: an address
_SCHEMED = re.compile(r"[A-Za-z][A-Za-z0-9+.-]{0,30}(?::|%3[Aa])(?:[/\\]|%2[Ff]|%5[Cc]){2}")
_HANDLE = re.compile(r"r-[a-z0-9]{8}")  # a handle as core/handles.py makes it


def shaped(url):
    """True for a text that has an address's shape."""
    return (isinstance(url, str) and len("https://") < len(url) <= URL_CAP
            and url.startswith(("http://", "https://"))
            and not any(char.isspace() or char in QUOTES or ord(char) < 32
                        or 127 <= ord(char) < 160 for char in url))


def _at(text, start, cut, ats, coded):
    """Where the login ends whose host part begins at `start`; -1 for
    none. That is the place of the last "@" before the next "/", "?" or
    "#". When an "@" stands behind that sign as well, it is the place of
    the text's last "@" instead, for a login that is there and for what
    has a colon and is no host for sure: typed raw (the head of this
    file). `cut` says the text was cut at its end: a login whose end
    cannot be seen then goes on to there, so the text's length is given.
    `ats` are the places of every "@" (_AT); `coded` says the "://" before
    `start` was written in %-codes."""
    found = (_END_CODED if coded else _END).search(text, start)
    if found is None and cut:
        return len(text)                # still open at the cut: its "@" may come later
    end = found.start() if found else len(text)
    index = bisect.bisect_left(ats, end) - 1
    at = ats[index] if index >= 0 and ats[index] >= start else -1
    if found is None:
        return at
    if at < 0:
        host = text[start:end]
        if not _COLON.search(host) or _PLACE.fullmatch(host):
            return -1                   # a host and nothing else
    if ats and ats[-1] > end:
        return ats[-1]                  # typed raw: up to the text's last "@"
    return len(text) if cut else at


def _values(text, cut, ats, within):
    """(start, end) of every login without a scheme that is a value of a
    query or a fragment ("u=user:pass@host"): what stands before the
    value's last "@" has a colon and is no time of day. One that the cut
    text ends in may have its "@" further on. A value that is an address
    with its scheme is not read here: _spans reads that one as what it
    is, so a page's "@name" behind its host makes no login of it.
    `within` are the (start, end) of the addresses in a free text, in
    their order: only a value inside one is read; None for a text that is
    an address as a whole."""
    place = 0
    for found in _VALUE.finditer(text):
        start, end = found.span(1)
        if within is not None:
            while place < len(within) and within[place][1] <= start:
                place += 1
            if place == len(within) or within[place][0] > start:
                continue                # no address stands here: a title's "&" or "="
        index = bisect.bisect_left(ats, end) - 1
        at = ats[index] if index >= 0 and ats[index] > start else -1
        if at < 0 and cut and end == len(text):
            at = end
        name = text[start:max(at, start)]
        if (name and _COLON.search(name) and not _TIME.fullmatch(name)
                and not _SCHEMED.match(name)):
            yield start, at


def _spans(text, address, cut):
    """(start, end) of every login in `text`, in their order and none
    inside another. Each place of the text is read a bounded number of
    times, however many "://" stand in it."""
    ats = [found.start() for found in _AT.finditer(text)]
    if not ats and not cut:
        return []                       # no "@" anywhere: nothing can be a login
    spans, pos, within = [], 0, None if address else []
    if address:                         # the address's own host part needs no scheme
        head = _HEAD.match(text).end()
        pos = head if text[:head].endswith(("/", "\\")) else 0
        at = _at(text, pos, cut, ats, False)
        if at > pos:
            spans.append((pos, at))
        pos = max(at, head)
    for found in _SEP.finditer(text, pos):
        start = found.end()
        if within is not None and (not within or start >= within[-1][1]):
            blank = _BLANK.search(text, start)      # an address in a free text ends here
            within.append((start, blank.start() if blank else len(text)))
        if start < pos:
            continue                    # inside a login that is taken already
        at = _at(text, start, cut, ats, "%" in found.group())
        if at > start:
            spans.append((start, at))
            pos = at
    merged = []
    for start, end in sorted(spans + list(_values(text, cut, ats, within))):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def unkeyed(text, address=False, cut=False, word=LOGIN):
    """`text` without a login inside an address (see the head of this
    file). `address` says the text is an address's own field: its login
    then needs no scheme before it. `cut` says the text was cut at its
    end. `word` is what stands in a login's place."""
    if not isinstance(text, str):
        return text
    out, done = [], 0
    for start, end in _spans(text, address, cut):
        out += [text[done:start], word]
        done = end
    return "".join(out + [text[done:]]) if out else text


def shown(value, cap=SHOWN, address=True):
    """`value` as one line of at most `cap` characters and without a
    login: an address of the room's lists as an errand shows it, or (with
    `address` false) a free text such as a title. None for nothing."""
    if not isinstance(value, str):
        return shape.clean(value, cap)
    text = shape.clean(value, len(value) + 1)
    window = text[:READ]                # as far as the mask reads; the cut to `cap` comes after
    cut = len(text) > len(window)
    return shape.clean(unkeyed(window, address, cut) + ("…" if cut else ""), cap)


def login(url):
    """The login inside an address of the room's lists, as it stands
    there; "" for none."""
    if not isinstance(url, str) or not _AT.search(url):
        return ""
    text = url.strip()[:READ]
    spans = _spans(text, True, False)
    return text[spans[0][0]:spans[0][1]] if spans else ""


def _ended(text, secret):
    """`text` without the start of the login `secret` that it ends in (a
    cut's mark and blanks may follow it). Such a start stands where a
    login does: behind a scheme's two slashes, or as the first thing
    behind what begins the text as an address. Behind a blank it counts
    only when it reaches the login's colon, and behind one slash never: a
    title's last word and an address's last part are not taken for one."""
    end = len(text.rstrip(_TAIL))
    colon = secret.find(":")
    for start in range(max(0, end - len(secret)), end):
        if not ((start <= 40 and _HEAD.fullmatch(text, 0, start))
                or _DOOR.search(text, max(0, start - 6), start)
                or (text[start - 1].isspace() and 0 <= colon < end - start)):
            continue
        if secret.startswith(text[start:end]):
            return text[:start] + LOGIN + text[end:]
    return text


def without(text, secret):
    """`text` (a title, the downloader's words) without the login `secret`
    of its entry's address, wherever it stands before an "@" as it does in
    the address. The downloader names the address it failed at, and what
    takes addresses out of its words knows a login only in one piece and
    behind a scheme. Only before an "@": a login that is a word of the
    text as well must not be told by the gaps it would leave. A login
    that was read up to the address's last "@" (typed raw) is also taken
    out as an address reader ends it, at the last "@" before the first
    "/", "?" or "#": a text may name it either way. And a text that
    ends inside the login loses the start of it that it ends in: that one
    has no "@" behind it (cut short, the head of this file)."""
    if not isinstance(text, str) or not secret:
        return text
    text = _ended(text, secret)         # first: a part of it may end in an "@" of its own
    found = _END.search(secret)         # typed raw: an address reader ends it sooner
    at = secret.rfind("@", 0, found.start()) if found else -1
    for one in (secret, secret[:at]) if at > 0 else (secret,):
        for sign in _SIGNS:
            text = text.replace(one + sign, LOGIN + sign)
    return text


def title(text, url, cap=200):
    """A title or a name of an entry as an errand shows it: without the
    login of the entry's address `url`, also when it is that address."""
    same = isinstance(text, str) and isinstance(url, str) and text.strip() == url.strip()
    return shown(without(text, login(url)), cap, same)


def plain(url):
    """True for an address an errand can be given back as a row shows it."""
    return shaped(url) and shown(url) == url


def handle(app, url):
    """The handle the address `url` of the room's lists goes out under
    (the same one for twenty minutes: rooms/clientparts.py)."""
    return clientparts.handle(app, ROOM, "url", url)


def named(app, url):
    """What an answer calls an address of the room's lists so that an
    errand can be given it back: the address, or its handle when no row
    can show it as it stands."""
    if plain(url) or not isinstance(url, str) or len(url) > KEPT:
        return shown(url)
    return handle(app, url)


def handled(app, row, url):
    """`row` (rooms/tubeparts.py: row) of the entry under `url`, with the
    entry's handle when its "url" is not the address as it stands (its
    "url_note" says so)."""
    if "url_note" in row:
        if isinstance(url, str) and len(url) <= KEPT:
            row["handle"] = handle(app, url)
        else:
            row["url_note"] = UNNAMED
    return row


def behind(app, text):
    """The address the handle `text` stands for; None for a text that is
    no handle. A handle the butler does not know (it never was one of this
    room's, or is too old) is refused."""
    if not isinstance(text, str) or not _HANDLE.fullmatch(text):
        return None
    kept = app.handles.get(ROOM, text)
    url = kept.get("url") if isinstance(kept, dict) else None
    if not isinstance(url, str):
        raise Refused("stale_handle", handles.STALE, 404)
    return url
