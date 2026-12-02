# rooms/butler/app/rooms/arrfile.py — what a store read inside a file of
# its library: the languages its sound tracks and its subtitle tracks name,
# the picture, the running time. Part of what the stores share (the film's
# status in rooms/moviesparts.py, an episode's in rooms/seriesviews.py).
# Only helpers: no errand lives here, nothing registers this module, and it
# asks no room anything.
#
# A store reads every file once when it takes it in (its "mediaInfo"):
# the languages of its tracks, the picture, the running time. A status
# passes that on without opening anything, so it tells which language a
# film is in and whether it has subtitles, where the file's name, size
# and quality alone do not.
#
# Two things are kept apart, because they are not the same. "audio" and
# "subtitles" are what the file's own tracks name, in the file's own codes
# (eng, jpn, spa ...), and a track often names none. "language" is what the
# store takes the file for: it reads that out of the release's name, and
# takes the title's original language when the name says none. Subtitles
# that lie beside the film as files of their own are not in here: the Files
# room shows them (files.list of the film's folder).

# What a track calls its language is a tag inside the downloaded file:
# whoever made the file wrote it. So nothing of this is passed on as free
# text: a language is a code of two or three letters (with a region), the
# picture's coding a short word, its size two numbers, the length a time,
# and the room's own language names are words of letters. A tag of any
# other shape counts as a track that names no language.

import re

from core import shape

NO_TRACK = "none in the file"
UNNAMED = "%d without a language"
TRACKS = 12                             # languages named in one answer
CODE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})?")
CODING = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .+-]{0,19}")
SIZE = re.compile(r"[1-9]\d{1,4}x[1-9]\d{1,4}")
LENGTH = re.compile(r"\d{1,3}(?::\d\d){1,2}")
NAME = re.compile(r"[A-Za-z][A-Za-z ()-]{1,29}")


def _named(text):
    """(the languages a list of the store names, each once and in its
    order; how many of its tracks name none). The store joins the tracks'
    languages with "/", and a track without one leaves an empty place
    ("eng//jpn"); "und" is the files' own word for "not determined"."""
    if not isinstance(text, str) or not text.strip():
        return [], 0
    named, bare = [], 0
    for part in text.split("/")[:64]:
        word = part.strip().lower()
        if not CODE.fullmatch(word) or word == "und":
            bare += 1                   # no code: a track that names no language
        elif word not in named:
            named.append(word)
    return named[:TRACKS], bare


def _tracks(text, count=None):
    """One line for the tracks of a kind: their languages, how many name
    none, or NO_TRACK. `count` is the store's own count of the tracks when
    it gives one (the sound's): a file with one track that names no
    language is told as that, not as a file without sound."""
    named, bare = _named(text)
    if not named and not bare and count:
        bare = count
    if not named and not bare:
        return NO_TRACK
    return ", ".join(named + ([UNNAMED % bare] if bare else []))


def inside(row):
    """What the store read in one file (`row`: a film's file or an
    episode's, as the store gives it): "audio", "subtitles", "video",
    "length" and "language", each only when the store says it. {} when it
    says nothing of the kind: it could not read the file, or `row` is no
    file's row."""
    if not isinstance(row, dict):
        return {}
    found = {}
    info = row.get("mediaInfo")
    if isinstance(info, dict):
        count = shape.whole(info.get("audioStreamCount"))
        if count or isinstance(info.get("audioLanguages"), str):
            found["audio"] = _tracks(info.get("audioLanguages"), count)
        if isinstance(info.get("subtitles"), str):
            found["subtitles"] = _tracks(info.get("subtitles"))
        picture = " ".join(
            word for word, shaped in ((info.get("videoCodec"), CODING),
                                      (info.get("resolution"), SIZE))
            if isinstance(word, str) and shaped.fullmatch(word))
        if picture:
            found["video"] = picture
        length = info.get("runTime")
        if isinstance(length, str) and LENGTH.fullmatch(length) and length.strip("0:"):
            found["length"] = length
    names = [one.get("name") for one in row.get("languages") or []
             if isinstance(one, dict)] if isinstance(row.get("languages"), list) else []
    names = [name for name in names if isinstance(name, str) and NAME.fullmatch(name)
             and name.lower() != "unknown"]
    if names:
        found["language"] = ", ".join(dict.fromkeys(names[:TRACKS]))
    return found


HELP = ("\"file\" also says what the room read inside the file when it took "
        "it in: audio and subtitles (the languages the file's own tracks "
        "name, in the file's codes such as eng or jpn; \"none in the file\" "
        "for no such track, and a count for tracks that name no language), "
        "video (the picture's coding and size) and length. \"language\" is "
        "what the room takes the file for, read from the release's name, or "
        "the title's original language when the name says none: a guess of "
        "the room, where audio is the file's own word. Subtitles that lie "
        "beside the file as files of their own show in files.list of its "
        "folder. No errand fetches subtitles.")
