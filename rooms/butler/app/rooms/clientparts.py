# rooms/butler/app/rooms/clientparts.py — what the two download clients and
# the indexers room share (rooms/usenet.py, torrents.py, indexers.py): the
# fence for the texts these rooms hand out, and which store a download
# belongs to.
#
# These three rooms know the most sensitive values of the house: the
# Usenet provider's host, the VPN exit address, tracker addresses with
# their passkeys, magnet links and the indexers' keys. An errand of theirs
# passes on named fields only, and every text among them goes through
# named() (a name: a job, a torrent, a release) or plain() (a message the
# room wrote), so that an address, a key, a hash or a job id that sits
# inside a text stays in the butler too. plain() also takes out bare host
# names and number addresses; a file name in a message goes with them,
# which is the price of never showing the provider's host. Client is the
# rooms' client: it does the same to an error text a room answers with.
#
# Only helpers: no errand lives here and nothing registers this module.

import re
import threading

from core import client as clientmod
from core import shape
from core.fence import FOLDERS as _FOLDERS
from core.fence import IN_A_NAME as _IN_A_NAME
from core.fence import named, said  # the rooms take them from here
from core.fence import without as _without
from core.opkit import Refused

# The shapes of an address in a message include a long number address with
# its port right behind it and no brackets, a short one of two colons
# ("fd00::2"), a host with an underscore in a part of its name or right
# behind it, and a host with a letter that is not an English one. So: an
# underscore ends an address like a blank does; a host's parts are letters
# of any alphabet, digits, "-" and "_"; a number address is a run of at
# least three colons between short groups of hex digits, however long, or a
# "::" with such a group on one side at least. A time ("10:15:30",
# "0:07:10") and a ratio have fewer colons and no "::" and stay; "a::b" in a
# sentence goes with the addresses, a name of program code joined by "::"
# ("module::name") and a "::" that stands alone do not (letters that are no
# hex digits).
# The dot between the parts is not always ".": the full stops of other
# scripts are read as one where a name is looked up, and "[.]" is how a
# text writes an address that nobody should click.
_DOT = "(?:\\.|\\[\\.\\]|[\u3002\uff0e\uff61])"
# A number address is one also where it is glued to a letter ("ip192.0.2.1",
# "192.0.2.1x"): only a digit or a dot before it, or a digit behind it, makes
# it part of a longer number. And a long one may stand right behind a word
# and a colon ("host:2001:db8::1"): that word stays, the address goes (the
# word is tried only when the whole is no address by itself).
_NUMBERS = re.compile(r"(?<![\d.])\d{1,3}(?:%s\d{1,3}){3}(?::\d{1,5})?(?!\d)" % _DOT)
_NUMBERS6 = re.compile(
    r"(?<![0-9A-Za-z:])((?:[A-Za-z][\w-]*:)??)(?:(?:[0-9A-Fa-f]{0,5}:){3,}[0-9A-Fa-f]{0,5}"
    r"|[0-9A-Fa-f]{1,4}::[0-9A-Fa-f]{0,5}|::[0-9A-Fa-f]{1,5})(?![0-9A-Za-z:])")
_HOST = re.compile(r"(?<![\w-])(?:[\w-]+%s)+[^\W\d_]{2,}(?::\d{1,5})?(?![^\W_])" % _DOT)
# what named() takes out (core/fence.py), and for a message these too
# (the long number address keeps the word that stood before it: its group)
_IN_A_MESSAGE = _IN_A_NAME + ((_NUMBERS, "(an address)"), (_NUMBERS6, r"\1(an address)"),
                              (_HOST, "(a host)"))

_LOCK = threading.Lock()
REUSE = 1200.0                          # a handle is given again for this long
KEPT = 2000

# the category a store gives its downloads in both clients -> the store's room
# (rooms/usenet/wire.sh and rooms/torrents/wire.sh make these four)
STORES = {"movies": "movies", "tv": "series", "music": "music", "books": "books"}
# The two ways a release comes ("via"). A list of one way that is empty
# while the other way has rows is not "the indexers offer nothing": that
# sentence sends its reader to the user and to a stop.
VIA = ("usenet", "torrent")
OTHER_WAY = ("Nothing is offered for this by %s right now. The other way "
             "(%s) the indexers offer %d: this errand with \"via\": \"%s\", "
             "or without \"via\", lists what there is.")


def other_way(via, count):
    """The note of a list of one way (`via`) that shows no row while the
    other way has `count`."""
    other = [way for way in VIA if way != via][0]
    return OTHER_WAY % (via, other, count, other)


# What a download client's or a store's own words for a failure mean, by
# words that stand in them (lower case); the first that fits is added.
MEANS = (
    ("cannot be completed", "the Usenet servers no longer hold enough of "
                            "this post: it is too old, or it was taken down"),
    ("failed to verify", "the downloaded archive is damaged, and the post "
                         "has nothing to repair it with"),
    ("not enough repair blocks", "too much of the post is missing to repair it"),
    ("requires a password", "the archive is locked with a password: such a "
                            "post is usually a fake"),
    ("encrypt", "the archive is locked with a password: such a post is "
                "usually a fake"),
    ("unwanted extension", "the post holds a kind of file the house "
                           "refuses: usually a fake"),
    ("not on your server", "none of the house's Usenet servers has this post"),
    ("disk is full", "the disk was full, or could not be written"),
    ("stalled with no connections", "the torrent client finds nobody who has it"),
    ("manually marked as failed", "dropped on purpose: by a retry with "
                                  "\"force\", or in the room's own page"),
)


def meaning(text):
    """`text` (the reason of a failure as a download client or a store
    worded it) with what it means added in brackets, when the house knows
    the words; else `text` as it is."""
    low = text.lower() if isinstance(text, str) else ""
    for words, means in MEANS:
        if words in low:
            return "%s (%s)" % (text, means)
    return text


def plain(value, cap=240):
    """A message one of the three rooms wrote, as said() (no address, key,
    hash, job id or folder) and with no host name and no number address in
    it either; None for nothing."""
    text = _without(_IN_A_MESSAGE, value, 2000)
    return shape.clean(_FOLDERS.sub("", text), cap) if text else None


class Client(clientmod.Client):
    """A room's client whose refusals carry no address either: what the
    room itself wrote into an error it answered goes through plain()."""

    def request(self, *args, **kwargs):
        try:
            return super().request(*args, **kwargs)
        except Refused as refused:
            if refused.error != "room_refused":
                raise
            raise Refused(refused.error, plain(refused.sentence, 300),
                          refused.status) from None


def handle(app, room, name, ident):
    """The handle a job or a torrent goes out under: {name: ident} behind
    it, for the errands of `room`. The same one is given for twenty
    minutes, so that a list asked for twice reads the same (core/again.py
    tells when an answer does not change) and a handle shown has ten
    minutes left at least."""
    kept = app.client("handles-" + room, dict)      # ident -> (handle, when)
    now = app.clock()
    with _LOCK:
        had = kept.get(ident)
        if had is not None and 0 <= now - had[1] < REUSE:
            try:
                app.handles.get(room, had[0])
                return had[0]
            except Refused:
                pass                    # the butler's list of handles dropped it
        made = app.handles.put(room, {name: ident})
        while len(kept) >= KEPT:
            del kept[next(iter(kept))]
        kept[ident] = (made, now)
        return made


def place(path, saved):
    """A download client's own path of something it saved, as the Files
    room names the place ("manga/mangas/A Volume", "inbox/A Release"), when
    it lies inside one of the folders `saved` ("/library/manga/",
    "/library/inbox/": the two the house lets a client save into besides
    its download folder); None for every other path, for the folder itself
    and for one that is no plain path there. No other folder of a client
    is ever passed on."""
    if (not isinstance(path, str) or len(path) > 400
            or not path.startswith(tuple(saved))):
        return None
    parts = path[len("/library/"):].strip("/").split("/")
    if len(parts) < 2 or any(
            not part or part.startswith(".") or "\\" in part
            or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in part)
            for part in parts):
        return None
    return "/".join(parts)


def store_of(category):
    """The store whose download a job or torrent of this category is
    ("movies", "series", "music", "books"), or None."""
    return STORES.get(str(category or "").strip().lower())


def cancelled(app):
    """{(a store's room, a download's id in upper case): when} for the
    downloads of a store that torrents.cancel or usenet.cancel ended in the
    client itself. The store is not told, and its own list goes on showing
    such a download for some minutes, often as stuck. rooms/downloads.py
    reads this, so that no status shows what the butler itself ended as on
    its way or stuck (a retry would then blocklist a release nothing is
    wrong with). Kept until the butler restarts."""
    return app.client("clients-cancelled", dict)


def cancel_noted(app, store, ident):
    """A cancel of a download client just ended the download `ident` of
    the room `store`."""
    kept = cancelled(app)
    with _LOCK:
        while len(kept) >= KEPT:
            del kept[next(iter(kept))]
        kept[(store, str(ident).upper())] = app.clock()


def behind_its_back(store):
    """What a store makes of a download that was ended in the client
    itself, for the answer of the errand that ended it."""
    return ("This was the %(room)s room's download, and that room is not "
            "told: `butler %(room)s.status` shows it as lost from now on "
            "(the room's own page may list it for some minutes more), and "
            "`butler %(room)s.retry` searches for another release. To end a "
            "store's download, `butler %(room)s.stop` is the cleaner errand: "
            "it also takes it out of that room's own list." % {"room": store})
