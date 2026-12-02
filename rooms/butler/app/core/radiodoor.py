# rooms/butler/app/core/radiodoor.py — the butler's second door: a socket
# file of its own (<directory>/radio.sock, mode 0600 in a directory of mode
# 700) for the radio of the World room, which mounts that directory
# read-only.
#
# The radio lets its listener wish for music, and what the house lacks is
# to be fetched. The World room holds no key and has no way out, and it
# reads books and file names that came from the internet. So it does not get the AI room's door (core/door.py): what
# answers here is a table of its own with three errands of the Music room,
#
#   music.find    {"q": words, "kind": "album"}    look an album up
#   music.add     {"album": id}                    want that one album
#   music.status  {"album": number}                where it stands
#
# each with exactly these arguments. No artist with its albums, no quality
# profile, no stop, no delete, no other room, no help and no key: whatever
# else is asked for is "nothing here". The three are the registry's own
# errands, the code the AI room's Claude runs, so a fetch the radio began
# is in the tally and `butler pending` lists it. A call here names no
# session: it can neither hold nor end the user's key (core/sure.py), and
# no errand behind the second look can be reached at all. Of an answer only
# the fields the radio needs leave (shown): no hint written for Claude, no
# release's name, no history.
#
# Nobody confirms what the radio wants, so this door counts: WANTS albums
# may be newly wanted within a day. After that music.add is refused until
# the oldest of them is a day old. Wanting again an album this door wanted
# within the day (the room's database was slow the first time) is not
# counted twice. The count is kept in memory, so a restart of the butler
# begins it anew. It is one line, like LIMIT in core/sure.py, and changing
# it is a change to the house's protection: the user's.
#
#   GET  /ping   {"ok": true}
#   POST /call   {"op", "args"} -> {"ok": true, "result": ...} or
#                {"ok": false, "error", "sentence"}, as at the other door
# There is no request log: nothing of a call or an answer is logged.

import threading

from core import client as clientmod
from core import door, registry, tallymark
from core.opkit import Refused

from rooms import music

SOCKET_NAME = "radio.sock"
AT_A_TIME = 4
WANTS = 10                              # albums newly wanted within DAY
DAY = 86400.0
ERRANDS = {"music.find": ("q", "kind"), "music.add": ("album",),
           "music.status": ("album",)}
ROW = ("kind", "album", "title", "by", "year")          # of a row music.find lists
VIEW = ("album", "state", "title", "by", "tracks")      # of an album's status

NOTHING = "There is nothing here."
SHAPE = ("The radio's door takes music.find with “q” and “kind”: “album”, "
         "music.add with “album” (an id from music.find, or the room's "
         "number) and music.status with “album” (the room's number), and "
         "nothing else.")
BUSY = "The butler is busy with the radio's errands; try again in a moment."
SPENT = ("The radio has had %d albums wanted within a day, and that is its "
         "limit. The next one can be wanted in about %d hour(s).")


class Wants:
    """The albums the radio had wanted within the last day: when each was
    counted, and the ids it is known by (the music database's, and the
    room's number once the room has given it one)."""

    def __init__(self, clock, most=WANTS):
        self._clock = clock
        self.most = most
        self._lock = threading.Lock()
        self._wants = []                # [when, {ids}], the oldest first

    def take(self, ident):
        """Count a want of the album `ident`, or refuse it; answers the
        want. One that was counted within the day is not counted again."""
        now = self._clock()
        with self._lock:
            self._wants = [want for want in self._wants if now - want[0] < DAY]
            for want in self._wants:
                if ident in want[1]:
                    return want
            if len(self._wants) >= self.most:
                left = self._wants[0][0] + DAY - now
                raise Refused("radio_budget", SPENT % (self.most, max(1, round(left / 3600))), 429)
            want = [now, {ident}]
            self._wants.append(want)
            return want

    def learn(self, want, number):
        """The room's number of an album that was wanted by its other id."""
        with self._lock:
            want[1].add(number)


def fits(name, args):
    """Do a call's arguments have exactly the shape this door takes? What
    an argument may hold beyond that (a text's length, a number's range) is
    the errand's own check."""
    if not isinstance(args, dict) or set(args) != set(ERRANDS[name]):
        return False
    if name == "music.find":
        return isinstance(args["q"], str) and args["kind"] == "album"
    album = args["album"]
    if name == "music.status":
        return type(album) is int
    return type(album) is int or (isinstance(album, str) and bool(music.MBID.fullmatch(album)))


def shown(name, result):
    """What of an errand's answer leaves through this door: the fields the
    radio needs, and no other."""
    if not isinstance(result, dict):
        return {}
    if name != "music.find":
        return {key: result[key] for key in VIEW if key in result}
    rows = result.get("found")
    out = {"found": [{key: row[key] for key in ROW if key in row}
                     for row in (rows if isinstance(rows, list) else [])
                     if isinstance(row, dict) and row.get("kind") == "album"]}
    if result.get("state") == "no_database":
        out["state"] = "no_database"
    return out


def run(app, wants, name, args, gone=None):
    """One errand of the radio's three; its result, or Refused."""
    if not isinstance(name, str) or name not in ERRANDS:
        raise Refused("unknown_op", NOTHING, 404)
    if not fits(name, args):
        raise Refused("bad_args", SHAPE)
    if any(not app.secrets.get(secret) for secret in music.SECRETS):
        raise clientmod.refusal("not_set_up", music.ROOM)
    op = app.ops[name]
    # counted before anything is sent: a want that fails half-way has counted
    want = wants.take(args["album"]) if name == "music.add" else None
    result = op.run(registry.Ctx(app, op, dict(args), None, gone))
    if want is not None and isinstance(result, dict) and type(result.get("album")) is int:
        wants.learn(want, result["album"])
    return shown(name, tallymark.public(result))


class Handler(door.Handler):
    """The other door's handler with this door's table."""
    wants = None
    busy = BUSY

    def ping(self):
        return {"ok": True}

    def errand(self, call):
        return run(self.app, self.wants, call["op"], call.get("args", {}),
                   lambda: door.left(self.connection))


def make_server(app, directory):
    """The server bound to <directory>/radio.sock (core/door.py:
    make_server says what the directory must be)."""
    return door.make_server(app, directory, SOCKET_NAME, Handler, AT_A_TIME,
                            wants=Wants(app.clock))


def start(app, directory):
    """The radio's door, served in a thread of its own. None, and one line
    in the log, when no directory is named or the socket cannot be made
    there: the butler runs on without it, and the radio fetches nothing."""
    if not directory:
        print("butler: no door for the radio", flush=True)
        return None
    try:
        server = make_server(app, directory)
    except (OSError, door.DoorRefused) as error:
        reason = str(error) if isinstance(error, door.DoorRefused) \
            else "error %s" % type(error).__name__
        print("butler: no door for the radio (%s)" % reason, flush=True)
        return None
    threading.Thread(target=server.serve_forever, name="butler-radio-door",
                     daemon=True).start()
    print("butler: the radio's door is open", flush=True)
    return server
