# rooms/vlc/app/engine/probe.py — asks VLC what a film holds: how long it
# is, its picture, its sound tracks, its subtitles, its tags.
#
# One short run of VLC answers it (engine/command.py, `asking`): the room's
# script inside VLC writes VLC's own table of the film's tracks as a line of
# JSON, and the picture's exact kind comes through a pipe as the head of a
# stream, the same way a played film's does. The run is ended as soon as
# both are there.
#
# Every word of the answer comes from a file of the library, by way of a
# program that read it: it is taken as hostile text. The line is capped,
# each value is checked for its type, names are cut and cleaned, and what
# the room goes on to decide by (the kinds of picture and sound) is never
# the film's own word but a name from the room's own lists below.

import json
import os
import re
import threading

from engine import codecs, command, process
from matroska import stream
from matroska.ebml import Bad

LINE_MOST = 256 * 1024
WAIT = 8.0                   # seconds VLC gets to answer
HEAD_MOST = 2 * 1024 * 1024  # bytes of the picture's stream that are looked at
TRACKS_MOST = 64
TEXT_MOST = 200

_FOURCC = re.compile(r"\(([^()]{1,4})\)\s*$")
_SIZE = re.compile(r"(\d{1,5})x(\d{1,5})")
_NUMBER = re.compile(r"(\d{1,7})")
_RATE = re.compile(r"(\d{1,4}(?:\.\d{1,9})?)")
RATE_LEAST, RATE_MOST = 1.0, 300.0     # pictures a second a film can have
PICTURES = {"h264": ("avc1", "h264", "x264"), "hevc": ("hevc", "hev1", "hvc1", "h265"),
            "av1": ("av01",), "vp9": ("vp90", "vp09"), "vp8": ("vp80", "vp08"),
            "mpeg4": ("mp4v", "xvid", "divx", "dx50", "fmp4", "mp4s", "div3"),
            "mpeg2": ("mpgv", "mp2v", "mp1v", "mpg2"), "wmv": ("wvc1", "wmv3", "wmv2", "wmv1"),
            "theora": ("theo",), "mjpeg": ("mjpg",)}
SOUNDS = {"aac": ("mp4a", "adts", "aac"), "mp3": ("mpga", "mp3"), "opus": ("opus",),
          "vorbis": ("vorb",), "flac": ("flac",), "ac3": ("a52", "ac-3", "ac3"),
          "eac3": ("eac3", "ec-3"), "dts": ("dts",), "truehd": ("mlp", "trhd"), "alac": ("alac",),
          "wma": ("wma2", "wma1", "wmap", "wmal"),
          "pcm": ("araw", "s16l", "s16b", "s24l", "s24b", "s32l", "f32l", "twos", "sowt", "lpcm")}
SUBTITLES = {"text": ("subt", "ssa", "ass", "tx3g", "wvtt", "stpp", "usf", "t140", "kate"),
             "picture": ("spu", "bdpg", "dvbs", "xsub")}
TAGS = ("title", "artist", "album", "date", "genre", "track_number")
# the names VLC has for the pictures the room can pass on as they are: only
# for these is the picture's own description waited for
_PASSED_ON = PICTURES["h264"] + PICTURES["hevc"] + PICTURES["av1"]


def _clean(value, most=TEXT_MOST):
    """A word of the film as one line that can be shown."""
    if not isinstance(value, str):
        return ""
    value = "".join(char if char.isprintable() else " " for char in value)
    return " ".join(value.split())[:most]


def _family(table, codec):
    """The room's name for the kind VLC calls `codec`, or "other"."""
    text = _clean(codec, 120).lower()
    found = _FOURCC.search(text)
    token = (found.group(1) if found else text).strip()
    for family, tokens in table.items():
        if token in tokens:
            return family
    return "other"


def rate_of(value):
    """Pictures a second from what a film (or VLC) says, or 0."""
    found = _RATE.search(_clean(value, 40)) if isinstance(value, str) else None
    try:
        rate = float(found.group(1)) if found else float(value)
    except (TypeError, ValueError):
        return 0
    return round(rate, 3) if RATE_LEAST <= rate <= RATE_MOST else 0


def read(line, picture=None):
    """The facts in VLC's line of JSON. picture: the stream.Track that came
    through the pipe, or None. Answers {"length": seconds, "picture": None
    or {"family", "name": the exact kind a browser is asked with or "",
    "width", "height", "rate": pictures a second or 0 when VLC does not
    say}, "sound": [{"id": the number VLC knows the track by, "family",
    "language", "title", "channels", "rate"}], "subtitles": [{"id",
    "family", "language", "title"}], "tags": {...}}, or None when the line
    says nothing."""
    try:
        told = json.loads(line.decode("utf-8", "replace"))
    except ValueError:
        return None
    if not isinstance(told, dict) or told.get("failed") or not isinstance(told.get("streams"), dict):
        return None
    length = told.get("length")
    facts = {"length": max(0.0, length / 1e6) if isinstance(length, (int, float)) else 0.0,
             "picture": None, "sound": [], "subtitles": [], "tags": {}}

    def order(name):
        found = _NUMBER.search(name) if isinstance(name, str) else None
        return int(found.group(1)) if found else 0

    for name in sorted(told["streams"], key=order)[:TRACKS_MOST]:
        about = told["streams"][name]
        if not isinstance(about, dict):
            continue
        kind = _clean(about.get("Type"), 20).lower()
        entry = {"id": None, "language": _clean(about.get("Language"), 60),
                 "title": _clean(about.get("Description"), 120)}
        if entry["title"].lower() in ("video", "audio", "subtitle"):
            entry["title"] = ""              # VLC's own word for a track without a name
        if kind == "video" and facts["picture"] is None:
            size = _SIZE.search(_clean(about.get("Video resolution"), 40))
            facts["picture"] = {"family": _family(PICTURES, about.get("Codec")), "name": "",
                                "width": int(size.group(1)) if size else 0,
                                "height": int(size.group(2)) if size else 0,
                                "rate": rate_of(about.get("Frame rate"))}
        elif kind == "audio":
            rate = _NUMBER.search(_clean(about.get("Sample rate"), 40))
            entry.update(family=_family(SOUNDS, about.get("Codec")),
                         channels=_clean(about.get("Channels") or about.get("Decoded channels"), 40),
                         rate=int(rate.group(1)) if rate else 0)
            facts["sound"].append(entry)
        elif kind == "subtitle":
            entry["family"] = _family(SUBTITLES, about.get("Codec"))
            facts["subtitles"].append(entry)
    ids = told.get("ids") if isinstance(told.get("ids"), dict) else {}
    for kind, name in (("sound", "audio"), ("subtitles", "spu")):
        numbers = ids.get(name)
        if isinstance(numbers, list) and len(numbers) == len(facts[kind]) and all(
                isinstance(number, int) and not isinstance(number, bool) and 0 <= number < 1 << 20 for number in numbers):
            for entry, number in zip(facts[kind], numbers):
                entry["id"] = number
    if picture is not None and facts["picture"] is not None:
        try:
            facts["picture"]["name"] = codecs.kind_of(picture.codec, picture.private).name
        except codecs.Unsupported:
            pass
        if picture.width and picture.height:
            facts["picture"].update(width=int(picture.width), height=int(picture.height))
    tags = told.get("meta")
    if isinstance(tags, dict):
        for name in TAGS:
            value = _clean(tags.get(name))
            if value:
                facts["tags"][name] = value
    if facts["picture"] is None and not facts["sound"]:
        return None
    return facts


def _head(pipe, found):
    """Read the picture's stream until its track is known, then only empty
    the pipe, so that VLC is never kept waiting by it."""
    reader = stream.Reader()
    taken = 0
    try:
        while True:
            data = os.read(pipe, 65536)
            if not data:
                break
            taken += len(data)
            if reader is not None:
                try:
                    reader.feed(data)
                except Bad:
                    reader = None
                    continue
                if reader.track is not None:
                    found.append(reader.track)
                    reader = None
                elif taken > HEAD_MOST:
                    reader = None
    except OSError:
        pass
    finally:
        os.close(pipe)


def ask(build, env, film, spawn=process.Process):
    """What VLC says `film` (a file the room opened; closed here) holds:
    the facts as `read` answers them, or None when VLC could not tell."""
    reading, writing = os.pipe()
    found = []
    try:
        run = spawn(command.asking(build, film.fileno(), writing), env,
                    keep=(film.fileno(), writing), capture=True)
        run.start()
    except Exception:
        os.close(reading)
        os.close(writing)
        film.close()
        raise
    os.close(writing)
    film.close()
    head = threading.Thread(target=_head, args=(reading, found), name="vlc-head", daemon=True)
    head.start()
    try:
        line = run.first_line(LINE_MOST, WAIT)
        # the script writes its line when VLC knows the tracks, then lets the
        # film run: the picture's head comes with its first pictures, a moment
        # later. A file of sound alone has none to wait for.
        if line and any(b'(%s)' % token.encode() in line for token in _PASSED_ON):
            for _ in range(24):
                if found or not head.is_alive():
                    break
                head.join(0.05)
    finally:
        run.kill()
    head.join(2.0)
    return read(line, found[0] if found else None) if line else None
