# rooms/vlc/app/media/plans.py — how a film is played through VLC: what a
# page asks for, checked against what the film holds, becomes the plan of a
# run (engine/command.Plan).
#
# A page asks for one of two ways. "copy": VLC passes the picture on as the
# film holds it and only makes the sound AAC; that costs little, and the
# room offers it for the kinds of picture it can hand a browser. "convert":
# VLC decodes the picture and makes it H.264, which every browser plays and
# into which VLC can draw a subtitle; that takes most of the server's
# processor for as long as it runs. A file without a picture is always
# "sound".
#
# Where a run begins matters to the second: the page shows the film's time
# and lays subtitles over it. VLC begins at the last picture before the
# moment asked for that a film can be entered at. For a Matroska film the
# room reads that moment from the film's own index and sends VLC exactly
# there, so the run's time is known (`exact`). For any other film it is
# only believed to be the moment asked for: the page then knows its clock
# may be some seconds out. (For a film in MP4 or MOV, `before`, the run
# itself still tells where it began: engine/timeline.py.)
#
# VLC has two readers for a Matroska film, and which one a run gets decides
# whether it works at all:
#   - A picture that is passed on and is H.264 or H.265 needs the second
#     one (`avformat`). Such films store some pictures ahead of the ones
#     shown before them; VLC's own reader guesses the moments of decoding
#     for those and loses pictures by it.
#   - Every other run does well with VLC's own reader (an AV1 picture
#     passed on, anything converted), with one exception that is most of a
#     library: the sound. A film's sound lies in blocks, and the usual
#     tools that wrap films put several pieces of sound into one block with
#     one moment for all of them. VLC's own reader gives the moment to the
#     first piece only, and for Opus sound VLC then throws away every piece
#     without one, which is most of them. The film reaches a browser with
#     only a small part of its sound, and stands still. VLC's second reader gives every piece its moment. So a
#     run whose sound is such a one gets the second reader too. For an AV1
#     picture VLC is then also told to pass everything through as that
#     reader hands it over (`plain`: engine/command.py says why, and why
#     for no other kind).
#   - But beside the second reader VLC draws no subtitle at all, from
#     inside the film or from a file. A run that draws one keeps VLC's own
#     reader. When its sound is one VLC's own reader loses, VLC is told to
#     bring no sound at all, and the room hands the film's own sound to the
#     browser as it lies in the film (engine/session.py), if the page says
#     its browser plays that kind; if not, the run is refused, and the page
#     shows the subtitle as text.
# With either reader a run begins at the moment the index names, for H.264,
# H.265 and AV1 pictures alike.
#
# Which track VLC is to take: by VLC's own number for it where the run reads
# the film as the asking did (every film that is not Matroska, and a
# Matroska film read by VLC's own reader), else by its place. A run that
# names another sound track than the first, or a subtitle, by that number
# is started held, so that VLC takes the track even where it would not by
# itself (engine/command.py says why).

from engine import codecs, command

COPY, CONVERT = command.COPY, command.CONVERT
REORDERING = ("h264", "hevc")      # kinds of picture that store pictures ahead of their showing
BEYOND = 0.05                # seconds VLC is sent past an entry, so that it lands on it and not before
# kinds of sound VLC's own reader loses pieces of (Matroska's names): VLC
# has no means of its own to reckon the moments of their pieces
LOST = ("A_OPUS",)
# what a page says its browser plays as it lies in a film -> Matroska's name
TAKEN = {"opus": "A_OPUS"}
# the wrappings VLC enters at the picture before the moment asked for (what
# the library says a file is, by its name): engine/timeline.py reckons a
# run's time by it
BEFORE = ("video/mp4", "video/quicktime")


class Refused(Exception):
    """A request that cannot be played as asked; `code` says why."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _number(value, least, most):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if least <= value <= most else None


def _lost_sound(index, audio):
    """The film's own sound track `audio` (counted from zero) when VLC's
    own reader would lose pieces of it, else None: its kind is one VLC
    cannot time by itself, and the film does not say how long a piece of
    it lasts."""
    if index is None:
        return None
    tracks = [track for track in index.tracks if track.kind == "audio"]
    if not 0 <= (audio or 0) < len(tracks):
        return None
    track = tracks[audio or 0]
    return track if track.codec in LOST and not track.piece_ns else None


def _taken(track, wanted):
    """Whether the page's browser plays the film's own sound `track` as it
    lies in the film, and the room can hand it on."""
    takes = wanted.get("takes")
    takes = [TAKEN.get(name) for name in takes[:8] if isinstance(name, str)] if isinstance(takes, list) else []
    if track.codec not in takes or track.locked or track.packed is not None:
        return False
    try:
        codecs.kind_of(track.codec, track.private)
    except codecs.Unsupported:
        return False                             # a head the room cannot rewrite for a browser
    return True


def make(facts, index, wanted, kind=""):
    """The command.Plan for `wanted` ({"mode": "copy" or "convert", "at":
    seconds, "audio": which sound track or None, "drawn": None, {"track":
    n} or {"file": n}, "height": pixels, "takes": the kinds of sound the
    page's browser plays as they lie in a film (["opus"])}) on a film with
    these `facts` and this Matroska `index` (or None); kind: what the
    library says the file is ("video/mp4", ...). Refused when the film
    cannot be played that way. A drawn subtitle file is only checked for
    its shape here: whoever starts the run opens it."""
    if not isinstance(facts, dict):
        raise Refused("unknown")
    length = facts.get("length") or 0.0
    at = _number(wanted.get("at", 0), 0, 1e7) or 0.0
    if length > 2:
        at = min(at, length - 1.0)
    sounds = facts.get("sound") or []
    audio = wanted.get("audio")
    audio = int(audio) if _number(audio, 0, len(sounds) - 1) is not None else None
    rate = (sounds[audio or 0].get("rate") if sounds else 0) or 48000
    picture = facts.get("picture")
    if not picture:
        if not sounds:
            raise Refused("unknown")
        return command.Plan(command.SOUND, start=at, exact=at == 0, audio=audio, rate=rate)
    mode = wanted.get("mode")
    if mode not in (COPY, CONVERT):
        raise Refused("bad_mode")
    chosen = None
    if mode == CONVERT:
        drawn = wanted.get("drawn")
        if isinstance(drawn, dict):
            track = _number(drawn.get("track"), 0, len(facts.get("subtitles") or []) - 1)
            file = _number(drawn.get("file"), 0, 64)
            if track is not None:
                chosen = ("track", int(track))
            elif file is not None:
                chosen = ("file", int(file))     # the number among the film's files; the session swaps it for the open file
            else:
                raise Refused("no_subtitle")
    elif not picture.get("name"):
        raise Refused("no_copy")
    height = _number(wanted.get("height"), 1, 100000)
    size = (_number(picture.get("width"), 1, 100000), _number(picture.get("height"), 1, 100000))
    told = dict(audio=audio, drawn=chosen, height=int(height) if height in command.STEPS else 720,
                size=size if None not in size else None, sound=bool(sounds), rate=rate,
                before=index is None and kind in BEFORE)
    lost = _lost_sound(index, audio) if sounds else None
    family = picture.get("family")
    if index is not None and chosen is None and (lost is not None or (mode == COPY and family in REORDERING)):
        told.update(reader="avformat", plain=lost is not None and family == "av1")
    else:
        # the run reads the film as the asking did: VLC's own numbers for its tracks hold
        number = _number(sounds[audio or 0].get("id"), 0, 1 << 20) if sounds else None
        told["audio_id"] = int(number) if number is not None else None
        if chosen is not None and chosen[0] == "track":
            number = _number((facts.get("subtitles") or [])[chosen[1]].get("id"), 0, 1 << 20)
            if number is not None:
                told["drawn"] = ("id", int(number))
    if index is None:
        return command.Plan(mode, start=at, exact=at == 0, **told)
    if chosen is not None and lost is not None:
        if not _taken(lost, wanted):
            raise Refused("no_drawing")
        told["own"] = lost
    entry = index.entry_before(at)
    if entry is None:
        if told.get("own") is not None:
            raise Refused("no_drawing")          # without an index the film's own sound cannot be laid beside the picture
        return command.Plan(mode, start=at, exact=at == 0, **told)
    return command.Plan(mode, start=entry[0], exact=True, seek=entry[0] + BEYOND if entry[0] > 0 else 0.0, **told)
