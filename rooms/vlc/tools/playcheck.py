#!/usr/bin/env python3
# rooms/vlc/tools/playcheck.py — the check on the library's films: plays one
# film of every kind the library holds through VLC, passed on and converted,
# and judges what comes back by numbers. Run by hand on the server against
# the room, or on your workstation against a trial (tools/trial.py).
#
#   python3 -I rooms/vlc/tools/playcheck.py [--door http://127.0.0.1:8083]
#           [--shelf series ...] [--all] [--only <kind>] [--seconds 6]
#           [--from-start] [--place 12,28]
#
# A kind is a kind of picture in a kind of wrapping ("av1 in Matroska").
# Of every kind the first film of at least half a minute is played (the
# longest one where none is that long): passed on from its start (where
# its picture can be passed on), passed on from its middle (with its last
# sound track where it has more than one: a jump and another track at
# once), and converted from its middle. The pieces are fetched as fast as
# they come, as a page does that fills what it keeps ahead, and read: when
# each picture and each piece of sound is shown and how long it lasts
# stands in the pieces themselves. A run fails unless
#   - its first piece of film came within FIRST_MOST seconds,
#   - it hands over as many pictures for a second of film as the film has:
#     for a Matroska film the room counts the film's own pictures in the
#     stretch the run covered (a film's head can name a rate its pictures
#     do not keep); for any other film it is the rate VLC reads off the
#     film, or else what the run's own pieces say (a few pictures may lack
#     at a run's two ends: VLC leaves some out where it enters a film),
#   - its sound is whole (as much sound as the stretch it covers, and it
#     begins where the picture begins) and never more than BEHIND_MOST
#     seconds behind the picture in what was handed over (while more sound
#     was still to come: a film whose sound is shorter than its picture
#     does not trail),
#   - and it did not fail or end early.
# One failure is the room's own safeguard and no fault: a film VLC cannot
# pass on whole (it loses pictures of it, or hands them over in clumps) is
# refused as passed on, and a page lets VLC convert it instead. Such a run
# is a SKIP line that says so; the film's converted run must still pass.
# A film of less than a second is a SKIP line too: it is over before
# anything can be judged (and before VLC's decoder has handed over a first
# picture to convert).
#
# It prints PASS/FAIL/SKIP lines with kinds, sizes and numbers only: never a
# title or a path. The login comes from the environment and is never
# printed: VLC_API_KEY (the room's key), or VLC_PASSWORD (it logs in as a
# page does: for a trial, which tells its password and no key). --all plays
# every film instead of one of each kind and names each by its place in the
# listing (#12); --only narrows to the kinds that hold the word;
# --from-start begins every run at the film's start (for a library of clips
# cut out of films, whose heads still tell the whole film's length);
# --place plays the films at those places of the listing and no others.
#
# Standard library only. It starts runs of VLC and ends every one; it uses
# the server's processor meanwhile and changes nothing.

import argparse
import http.client
import json
import os
import signal
import struct
import sys
import time
import urllib.parse

FIRST_MOST = 3.0             # seconds until the first piece of film
BEHIND_MOST = 2.0            # seconds of film the sound may trail the picture
RATE_OFF = 0.02              # how far the pictures a second may lie from the film's own (a fiftieth)
EDGE = 4                     # pictures a run may differ from the film's own count at the two ends of its stretch
WHOLE_LEAST = 0.97           # of the stretch its pieces cover, a sound must hold this much
APART_MOST = 0.5             # seconds the sound may begin after the picture
SHORT = 2.0                  # seconds of film below which a run's pictures a second say nothing
TINY = 1.0                   # seconds below which a film is not played at all
LONG = 30.0                  # seconds a film should have to stand for its kind
SHELVES = ("series", "movies", "tube")
HARD_END = 900               # seconds after which the whole check gives up (more for --all: see run)


class Room:
    """The room's calls, with the login from the environment."""

    def __init__(self, door):
        parts = urllib.parse.urlsplit(door)
        self.host, self.port = parts.hostname, parts.port or 80
        self.base = parts.path.rstrip("/") + "/vlc"
        self.head = {}
        key, password = os.environ.get("VLC_API_KEY", ""), os.environ.get("VLC_PASSWORD", "")
        if key:
            self.head = {"Authorization": "Bearer " + key}
        elif password:
            status, head, _ = self.call("POST", "/login", urllib.parse.urlencode({"password": password}),
                                        {"Content-Type": "application/x-www-form-urlencoded",
                                         "Sec-Fetch-Site": "same-origin"})
            cookie = head.get("set-cookie", "").split(";")[0]
            if status != 303 or not cookie.startswith("vlc_session="):
                raise SystemExit("playcheck: the room refused the login")
            self.head = {"Cookie": cookie, "Sec-Fetch-Site": "same-origin"}
        else:
            raise SystemExit("playcheck: neither VLC_API_KEY nor VLC_PASSWORD is in the environment")

    def call(self, method, path, body=None, head=None, timeout=120):
        link = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        head = dict(self.head, **(head or {}))
        if isinstance(body, dict):
            body = json.dumps(body)
            head["Content-Type"] = "application/json"
        try:
            link.request(method, self.base + path, body, head)
            answer = link.getresponse()
            data = answer.read()
            return answer.status, {name.lower(): value for name, value in answer.getheaders()}, data
        finally:
            link.close()

    def told(self, path):
        status, _, data = self.call("GET", "/api/" + path)
        if status != 200:
            return None
        try:
            return json.loads(data)
        except ValueError:
            return None


def films(node):
    for file in node.get("files", []):
        if file.get("kind") == "video":
            yield file["id"]
    for child in node.get("folders", []):
        yield from films(child)


def piece(data, scale):
    """(the film's second a piece begins at, the second it ends at, how many
    pictures or pieces of sound it holds, how long the usual one lasts in
    seconds): read off the piece's own tables."""
    at = data.index(b"tfdt")
    begin = struct.unpack(">Q", data[at + 8:at + 16])[0]
    at = data.index(b"trun")
    flags = struct.unpack(">I", data[at + 4:at + 8])[0] & 0xFFFFFF
    count = struct.unpack(">I", data[at + 8:at + 12])[0]
    pos = at + 12 + (4 if flags & 1 else 0) + (4 if flags & 4 else 0)
    step = sum(4 for bit in (0x100, 0x200, 0x400, 0x800) if flags & bit)
    lasts = [struct.unpack(">I", data[pos + n * step:pos + n * step + 4])[0] for n in range(count)]
    usual = sorted(lasts)[len(lasts) // 2] if lasts else 0
    return begin / scale, (begin + sum(lasts)) / scale, count, usual / scale


class Seen:
    """What a run handed over of one track."""

    def __init__(self):
        self.begin = self.end = None
        self.count = 0
        self.held = 0.0          # seconds its pieces hold, added up
        self.usual = []

    def take(self, begin, end, count, usual):
        if self.begin is None:
            self.begin = begin
        self.end = end if self.end is None else max(self.end, end)
        self.count += count
        self.held += end - begin
        self.usual.append(usual)

    def span(self):
        return (self.end - self.begin) if self.begin is not None else 0.0


def play(room, ident, mode, seconds, at=0, audio=None):
    """One run, fetched for `seconds`: a dict of what was seen, or a
    sentence when the room refused it."""
    began = time.monotonic()
    wanted = {"id": ident, "mode": mode, "at": at, "height": 720}
    if audio is not None:
        wanted["audio"] = audio
    status, _, data = room.call("POST", "/api/sessions", wanted)
    if status != 200:
        try:
            return "refused (%d %s)" % (status, json.loads(data).get("error"))
        except ValueError:
            return "refused (%d)" % status
    session = json.loads(data)["session"]
    picture, sound = Seen(), Seen()
    first = None
    tracks = {}
    behind = 0.0
    trailed = []                 # how far the sound lay behind the picture after each answer since the last sound
    rate = 48000
    number = 0
    state = "more"
    try:
        while time.monotonic() - began < seconds and state == "more":
            number += 1
            status, head, data = room.call("GET", "/api/sessions/%s/%d" % (session, number))
            if status != 200:
                state = "failed (the room answered %d)" % status
                break
            told = json.loads(head.get("x-vlc-answer", "{}"))
            tracks = told.get("tracks") or tracks
            pos = 0
            for kind, length in told.get("parts", []):
                part = data[pos:pos + length]
                pos += length
                if kind == "a":
                    where = part.index(b"mdhd")
                    rate = struct.unpack(">I", part[where + 16:where + 20])[0] or 48000
                elif kind == "V":
                    picture.take(*piece(part, 1000))
                    if first is None:
                        first = time.monotonic() - began
                elif kind == "A":
                    sound.take(*piece(part, rate))
                    if first is None:
                        first = time.monotonic() - began
            # the sound trailed only if more of it came afterwards: else the film's sound had ended
            if any(kind == "A" for kind, _ in told.get("parts", [])):
                behind = max([behind] + trailed)
                trailed = []
            if picture.end is not None and "a" in tracks:
                trailed.append(picture.end - (sound.end if sound.end is not None else picture.begin))
            state = told.get("state", "failed")
            if state == "failed":
                state = "failed (%s)" % (told.get("why") or "no reason given")
    finally:
        room.call("DELETE", "/api/sessions/" + session)
    return {"first": first, "picture": picture, "sound": sound, "tracks": tracks, "behind": behind,
            "state": state, "took": time.monotonic() - began}


def judge(seen, facts, mode, counted=None):
    """(the faults of a run as words, its numbers as one line). counted:
    asks the room how many pictures the film itself holds between two of
    its seconds (None when it cannot tell)."""
    if isinstance(seen, str):
        return [seen], ""
    faults = []
    picture, sound, tracks = seen["picture"], seen["sound"], seen["tracks"]
    if seen["state"].startswith("failed"):
        faults.append("the run " + seen["state"])
    if seen["first"] is None:
        return faults + ["no piece of film came in %.0f s" % seen["took"]], ""
    if seen["first"] > FIRST_MOST:
        faults.append("the first piece took %.1f s (at most %.0f)" % (seen["first"], FIRST_MOST))
    own = ((facts.get("picture") or {}).get("rate") or 0.0)
    said = "the film's own"
    if picture.count < 2 or picture.span() <= 0:
        faults.append("only %d pictures came" % picture.count)
        a_second = 0.0
    elif picture.span() < SHORT:
        a_second = picture.count / picture.span()        # too short a stretch to say more than: pictures came
        said = "too short a stretch to judge"
    else:
        a_second = picture.count / picture.span()
        usual = sorted(picture.usual)[len(picture.usual) // 2]
        shift = seen["tracks"].get("shift") or 0.0
        held = counted(picture.begin - shift, picture.end - shift) if counted is not None else None
        if held is not None:
            own, said = held / picture.span(), "the film's own, counted"
            off = abs(picture.count - held) > EDGE + held * RATE_OFF / 2
        elif own:
            wanted = own * picture.span()
            off = abs(picture.count - wanted) > EDGE + wanted * RATE_OFF
        else:
            # the film does not say: then no picture may be missing among those that came. A piece
            # counts its pictures' lengths in thousandths of a second, so the usual length is a
            # thousandth out at most
            own, said = (1.0 / usual if usual > 0 else 0.0), "what its pieces say"
            off = usual > 0 and abs(1.0 / a_second - usual) > 0.001 + usual * RATE_OFF
        if off:
            faults.append("%.2f pictures a second of film, where %s rate is %.2f" % (a_second, said, own))
    wants_sound = bool(facts.get("sound"))
    whole = 0.0
    if wants_sound and "a" not in tracks:
        faults.append("the film has sound and the run brought none")
    elif wants_sound:
        whole = sound.held / sound.span() if sound.span() > 0 else 0.0
        if whole < WHOLE_LEAST:
            faults.append("the sound has holes: %.0f %% of the stretch it covers" % (100 * whole))
        if picture.begin is not None and sound.begin is not None and sound.begin - picture.begin > APART_MOST:
            faults.append("the sound begins %.1f s after the picture" % (sound.begin - picture.begin))
        if seen["behind"] > BEHIND_MOST:
            faults.append("the sound was %.1f s behind the picture (at most %.0f)" % (seen["behind"], BEHIND_MOST))
    film = picture.span()
    line = ("first piece %.2f s; %.0f s of film in %.0f s (%.1f times watching speed); %.2f pictures a second "
            "(%s: %.2f); sound %s; begins at %.1f s (%s)" % (
                seen["first"], film, seen["took"], film / max(seen["took"] - seen["first"], 0.1), a_second, said, own,
                ("whole, at most %.1f s behind" % seen["behind"]) if wants_sound and "a" in tracks and whole >= WHOLE_LEAST
                else ("none in the film" if not wants_sound else "FAULTY"),
                tracks.get("first", 0.0), "known" if tracks.get("exact") else "believed"))
    return faults, line


def run():
    parser = argparse.ArgumentParser(description="One film of every kind through VLC, judged by numbers.")
    parser.add_argument("--door", default="http://127.0.0.1:8083")
    parser.add_argument("--shelf", action="append")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--only", default="")
    parser.add_argument("--seconds", type=float, default=6.0)
    parser.add_argument("--from-start", action="store_true")
    parser.add_argument("--place", default="")
    args = parser.parse_args()
    places = {int(word) for word in args.place.split(",") if word.strip().isdigit()}
    args.all = args.all or bool(places)
    most = HARD_END * (8 if args.all else 1)
    signal.signal(signal.SIGALRM, lambda number, frame: sys.exit("playcheck: gave up after %d s" % most))
    signal.alarm(most)
    room = Room(args.door)
    failed = 0
    kinds = {}                       # kind -> [(place in the listing, id, what the room says about it)]
    place = 0
    for shelf in args.shelf or SHELVES:
        listing = room.told("library/" + shelf)
        if listing is None:
            print("SKIP vlc e2e the %s shelf: the room does not list it" % shelf)
            continue
        for ident in films(listing["root"]):
            place += 1
            if places and place not in places:
                continue
            about = room.told("media/" + ident) or {}
            facts = about.get("facts")
            if not isinstance(facts, dict) or not facts.get("picture"):
                continue                 # no film VLC can tell anything about: nothing to play
            wrapping = "Matroska" if facts.get("matroska") else (about.get("type") or "a wrapping no browser knows")
            kind = "%s in %s" % (facts["picture"].get("family") or "other", wrapping)
            if args.only and args.only not in kind:
                continue
            kinds.setdefault(kind, []).append((place, ident, facts))
    if not kinds:
        print("SKIP vlc e2e: the library holds no film VLC can tell anything about")
        return 0
    for kind in sorted(kinds):
        # one film stands for its kind: the first that is long enough, else the longest
        chosen = sorted(kinds[kind], key=lambda one: -min(one[2].get("length") or 0.0, LONG))[:1]
        for place, ident, facts in (kinds[kind] if args.all else chosen):
            picture = facts["picture"]
            name = "%s%s, %sx%s, sound %s" % (
                kind, " #%d" % place if args.all else " (%d of them)" % len(kinds[kind]),
                picture.get("width"), picture.get("height"),
                "+".join(one.get("family", "?") for one in facts.get("sound", [])) or "none")
            if 0 < (facts.get("length") or 0.0) < TINY:
                print("SKIP vlc e2e %s: a film of %.1f s is too short to be judged" % (name, facts["length"]))
                continue
            # a jump into a film of a few seconds leaves nothing to judge
            start = args.from_start or (facts.get("length") or 0.0) < 3 * args.seconds
            middle = 0 if start else round(facts["length"] * 0.6)
            where = "start" if start else "middle"
            last = len(facts.get("sound", [])) - 1
            ways = []
            if picture.get("name"):
                ways.append(("passed on, from the start", "copy", args.seconds, 0, None))
                if last > 0:
                    ways.append(("passed on, from the %s, the last sound" % where, "copy", args.seconds, middle, last))
                elif not start:
                    ways.append(("passed on, from the middle", "copy", args.seconds, middle, None))
            ways.append(("converted, from the %s" % where, "convert", 2 * args.seconds, middle, None))
            def counted(first, last, ident=ident):
                told = room.told("pictures/%s?from=%.3f&to=%.3f" % (ident, max(0.0, first), max(0.0, last)))
                return told.get("count") if isinstance(told, dict) else None
            for label, mode, seconds, at, audio in ways:
                seen = play(room, ident, mode, seconds, at, audio)
                if mode == "copy" and isinstance(seen, dict) and seen["state"] in ("failed (lost)", "failed (kind)"):
                    print("SKIP vlc e2e %s, %s: VLC cannot pass this film on whole (%s); a page lets VLC convert it" % (
                        name, label, "it loses pictures" if "lost" in seen["state"] else "its pictures come in clumps"))
                    continue
                faults, line = judge(seen, facts, mode, counted if facts.get("matroska") else None)
                if faults:
                    failed += 1
                    print("FAIL vlc e2e %s, %s: %s%s" % (name, label, "; ".join(faults), (" [" + line + "]") if line else ""))
                else:
                    print("PASS vlc e2e %s, %s: %s" % (name, label, line))
                sys.stdout.flush()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run())
