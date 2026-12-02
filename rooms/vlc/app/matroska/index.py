# rooms/vlc/app/matroska/index.py — what a Matroska film of the library says
# about itself at its front and in its index: its tracks, the moments it
# can be entered at, and its chapters.
#
# The room needs this for three things VLC does not tell it: at exactly
# which moment a film can be entered (when VLC passes the picture on as it
# is, it begins at such a picture, and only the film's own index says
# when that is), which of its subtitle tracks are text the room can read
# itself, and when its chapters begin.
#
# Only the few parts that are wanted are read, by their place: the film's
# pictures and sound are never touched. A film came from the internet, so
# every part is capped (a part larger than its cap is Bad, and so is one
# that names more than the room keeps), and whatever is odd is refused
# rather than guessed.

import bisect

from matroska import ebml
from matroska.ebml import Bad

CAPS = {ebml.SEEKHEAD: 1 << 20, ebml.INFO: 1 << 20, ebml.TRACKS: 8 << 20, ebml.CHAPTERS: 4 << 20,
        ebml.CUES: 48 << 20}
TRACKS_MOST = 128
CUES_MOST = 2000000
CHAPTERS_MOST = 2000
PRIVATE_MOST = 1 << 20       # a track's own head (a subtitle track's styles)
HOPS_MOST = 40000            # parts passed over in search of an index that no table names
KINDS = {1: "video", 2: "audio", 17: "subtitle"}
# subtitle tracks whose blocks are text the room can show itself
TEXT = {"S_TEXT/UTF8": "srt", "S_TEXT/ASCII": "srt", "S_TEXT/ASS": "ass", "S_TEXT/SSA": "ass",
        "S_ASS": "ass", "S_SSA": "ass", "S_TEXT/WEBVTT": "vtt"}


class Track:
    """One track. kind: "video", "audio", "subtitle" or ""; packed: how its
    blocks are stored: None (as they are), ("zlib", b"") or ("strip", the
    bytes every block was shortened by); locked: it is encrypted; piece_ns:
    how long one picture or piece of sound lasts in nanoseconds, or 0 when
    the film does not say."""

    __slots__ = ("number", "kind", "codec", "language", "name", "private", "packed", "locked", "piece_ns")

    def __init__(self):
        self.number = 0
        self.kind = ""
        self.codec = ""
        self.language = ""
        self.name = ""
        self.private = b""
        self.packed = None
        self.locked = False
        self.piece_ns = 0


class Index:
    """A film's index. scale: nanoseconds one tick lasts; length: seconds,
    or 0 when the film does not say; entries: number of a track -> [(the
    second it can be entered at, where the cluster lies)] in rising order;
    chapters: [(second, name)]; first: where the first cluster lies."""

    def __init__(self):
        self.scale = 1000000
        self.length = 0.0
        self.tracks = []
        self.entries = {}
        self.chapters = []
        self.first = 0
        self.end = 0

    def picture(self):
        """The film's picture track, or None."""
        return next((track for track in self.tracks if track.kind == "video"), None)

    def subtitles(self):
        return [track for track in self.tracks if track.kind == "subtitle"]

    def entry_before(self, second):
        """(the last second at or before `second` at which the picture can
        be entered, where its cluster lies), or None when the film has no
        index."""
        picture = self.picture()
        entries = self.entries.get(picture.number) if picture is not None else None
        if not entries:
            return None
        at = bisect.bisect_right(entries, (second + 0.0005, float("inf"))) - 1
        return entries[max(at, 0)]


def _track(buf, begin, end):
    track = Track()
    for ident, a, b in ebml.children(buf, begin, end):
        if ident == ebml.TRACK_NUMBER:
            track.number = ebml.uint(buf, a, b)
        elif ident == ebml.TRACK_TYPE:
            track.kind = KINDS.get(ebml.uint(buf, a, b), "")
        elif ident == ebml.CODEC_ID:
            track.codec = bytes(buf[a:min(b, a + 64)]).split(b"\0", 1)[0].decode("ascii", "replace")
        elif ident == ebml.TRACK_NAME:
            track.name = ebml.text(buf, a, b)
        elif ident == ebml.TRACK_LANGUAGE and not track.language:
            track.language = ebml.text(buf, a, b)[:16]
        elif ident == ebml.TRACK_LANGUAGE_BCP47:
            track.language = ebml.text(buf, a, b)[:16]
        elif ident == ebml.CODEC_PRIVATE:
            if b - a <= PRIVATE_MOST:
                track.private = bytes(buf[a:b])
        elif ident == ebml.DEFAULT_DURATION:
            track.piece_ns = ebml.uint(buf, a, b)
        elif ident == ebml.CONTENT_ENCODINGS:
            for _, c, d in ebml.children(buf, a, b):
                for inner, e, f in ebml.children(buf, c, d):
                    if inner == ebml.CONTENT_ENCRYPTION:
                        track.locked = True
                    elif inner == ebml.CONTENT_COMPRESSION:
                        algo, settings = 0, b""
                        for part, g, h in ebml.children(buf, e, f):
                            if part == ebml.CONTENT_COMP_ALGO:
                                algo = ebml.uint(buf, g, h)
                            elif part == ebml.CONTENT_COMP_SETTINGS:
                                settings = bytes(buf[g:min(h, g + 4096)])
                        if algo == 0:
                            track.packed = ("zlib", b"")
                        elif algo == 3:
                            track.packed = ("strip", settings)
                        else:
                            track.locked = True      # a packing the room does not undo
    return track


def _entries(buf, begin, end, index, segment):
    count = 0
    for ident, a, b in ebml.children(buf, begin, end):
        if ident != ebml.CUE_POINT:
            continue
        moment = None
        places = []
        for part, c, d in ebml.children(buf, a, b):
            if part == ebml.CUE_TIME:
                moment = ebml.uint(buf, c, d)
            elif part == ebml.CUE_TRACK_POSITIONS:
                number = place = None
                for inner, e, f in ebml.children(buf, c, d):
                    if inner == ebml.CUE_TRACK:
                        number = ebml.uint(buf, e, f)
                    elif inner == ebml.CUE_CLUSTER_POSITION:
                        place = ebml.uint(buf, e, f)
                if number is not None and place is not None:
                    places.append((number, place))
        if moment is None:
            continue
        for number, place in places:
            count += 1
            if count > CUES_MOST:
                raise Bad("index too long")
            index.entries.setdefault(number, []).append((moment * index.scale / 1e9, segment + place))
    for found in index.entries.values():
        found.sort()


def _chapters(buf, begin, end, index, depth=0):
    for ident, a, b in ebml.children(buf, begin, end):
        if ident == ebml.EDITION_ENTRY and depth == 0:
            _chapters(buf, a, b, index, 1)
        elif ident == ebml.CHAPTER_ATOM and depth >= 1:
            moment, name, hidden = None, "", False
            for part, c, d in ebml.children(buf, a, b):
                if part == ebml.CHAPTER_TIME_START:
                    moment = ebml.uint(buf, c, d) / 1e9
                elif part == ebml.CHAPTER_FLAG_HIDDEN:
                    hidden = bool(ebml.uint(buf, c, d))
                elif part == ebml.CHAPTER_DISPLAY and not name:
                    for inner, e, f in ebml.children(buf, c, d):
                        if inner == ebml.CHAP_STRING:
                            name = ebml.text(buf, e, f)
            if moment is not None and not hidden and len(index.chapters) < CHAPTERS_MOST:
                index.chapters.append((moment, name))
    if depth == 0:
        index.chapters.sort()


def is_matroska(file):
    """Whether the file begins as a Matroska file does."""
    return file.read(0, 4) == b"\x1a\x45\xdf\xa3"


def read(file):
    """The Index of `file` (an ebml.File); Bad when it is no Matroska or
    says what cannot be true."""
    found = file.head(0)
    if found is None or found[0] != ebml.EBML or found[1] is None:
        raise Bad("no Matroska")
    found = file.head(found[2] + found[1])
    if found is None or found[0] != ebml.SEGMENT:
        raise Bad("no segment")
    segment = found[2]
    index = Index()
    index.end = file.length if found[1] is None else min(file.length, segment + found[1])
    length_ticks = 0.0
    seen, named = set(), {}          # parts read; parts the film's own table names: number -> place

    def take(ident, begin, size):
        nonlocal length_ticks
        if ident in seen:
            return
        seen.add(ident)
        buf = file.exactly(begin, size, CAPS[ident])
        if ident == ebml.SEEKHEAD:
            for part, a, b in ebml.children(buf):
                if part != ebml.SEEK:
                    continue
                what = place = None
                for inner, c, d in ebml.children(buf, a, b):
                    if inner == ebml.SEEK_ID:
                        what = ebml.uint(buf, c, d)
                    elif inner == ebml.SEEK_POSITION:
                        place = ebml.uint(buf, c, d)
                if what in CAPS and place is not None:
                    named.setdefault(what, segment + place)
        elif ident == ebml.INFO:
            for part, a, b in ebml.children(buf):
                if part == ebml.TIMESTAMP_SCALE:
                    index.scale = ebml.uint(buf, a, b) or 1000000
                elif part == ebml.DURATION:
                    length_ticks = ebml.real(buf, a, b)
        elif ident == ebml.TRACKS:
            for part, a, b in ebml.children(buf):
                if part == ebml.TRACK_ENTRY:
                    if len(index.tracks) >= TRACKS_MOST:
                        raise Bad("too many tracks")
                    index.tracks.append(_track(buf, a, b))
        elif ident == ebml.CUES:
            _entries(buf, 0, len(buf), index, segment)
        elif ident == ebml.CHAPTERS:
            _chapters(buf, 0, len(buf), index)

    # the film's front: everything before its first cluster
    pos = segment
    for _ in range(256):
        found = file.head(pos)
        if found is None or pos >= index.end:
            break
        ident, size, begin = found
        if ident == ebml.CLUSTER:
            index.first = pos
            break
        if size is None:
            raise Bad("part without a size")
        if ident in CAPS:
            take(ident, begin, size)
        pos = begin + size
    # what lies behind the clusters, by the film's own table of its parts
    for ident in (ebml.INFO, ebml.TRACKS, ebml.CHAPTERS, ebml.CUES):
        place = named.get(ident)
        if ident in seen or place is None or not segment <= place < index.end:
            continue
        found = file.head(place)
        if found is not None and found[0] == ident and found[1] is not None:
            take(ident, found[2], found[1])
    if ebml.CUES not in seen and index.first:
        _hop_to_entries(file, index, take)
    if ebml.TRACKS not in seen:
        raise Bad("no tracks")
    # the Info part is read first, so the scale is known by now; a table
    # that named the index before it would have had its moments mis-scaled
    index.length = max(0.0, length_ticks * index.scale / 1e9)
    return index


def _hop_to_entries(file, index, take):
    """A film whose table does not name its index: pass over its clusters,
    one head each, and take the index where it lies."""
    pos = index.first
    for _ in range(HOPS_MOST):
        found = file.head(pos)
        if found is None or found[1] is None or pos >= index.end:
            return
        ident, size, begin = found
        if ident == ebml.CUES:
            take(ident, begin, size)
            return
        pos = begin + size
