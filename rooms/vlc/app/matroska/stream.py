# rooms/vlc/app/matroska/stream.py — what VLC hands the room while it plays:
# a Matroska stream with one track, read as it arrives.
#
# VLC writes picture and sound as two such streams (engine/command.py says
# why). Each begins with a head that names the track (its kind of picture or
# sound and what a decoder needs to begin), and goes on as clusters of
# blocks: one block is one picture or one piece of sound, with the moment it
# belongs to on VLC's own clock, in milliseconds.
#
# The bytes come in pieces of any size, so the reader keeps what it could not
# finish and goes on at the next piece. It hands out what it understood:
# first the Track, then the Blocks. VLC reads films that came from the
# internet and could be made to write anything, so nothing is believed
# beyond a cap: a block larger than BLOCK_MAX or a head larger than HEAD_MAX
# ends the stream as Bad.

from matroska import ebml
from matroska.ebml import Bad

BLOCK_MAX = 48 * 1024 * 1024         # one picture of a film, generously
HEAD_MAX = 4 * 1024 * 1024           # the track's description
VIDEO, AUDIO = "video", "audio"
_KINDS = {1: VIDEO, 2: AUDIO}
# parts that are read whole before they are looked at
_WHOLE = frozenset((ebml.EBML, ebml.INFO, ebml.TRACKS, ebml.CLUSTER_TIMESTAMP, ebml.SIMPLE_BLOCK,
                    ebml.BLOCK_GROUP))


class Track:
    """The one track of a stream. kind: "video" or "audio"; codec:
    Matroska's name for it; private: what a decoder needs to begin; width,
    height: a picture's size in pixels; shape: (width, height) the picture
    is to be shown as, in any unit (only their ratio counts), or None when
    the stream names none: its pixels are square then."""

    __slots__ = ("kind", "codec", "private", "width", "height", "shape", "rate", "channels", "frame_ns")

    def __init__(self):
        self.kind = ""
        self.codec = ""
        self.private = b""
        self.width = self.height = 0
        self.shape = None
        self.rate = 0.0
        self.channels = 0
        self.frame_ns = 0            # how long one picture lasts, when the stream says so


class Block:
    """One picture or one piece of sound. time: its moment on VLC's clock,
    in milliseconds; key: a picture that needs no other to be shown."""

    __slots__ = ("time", "key", "data")

    def __init__(self, time, key, data):
        self.time = time
        self.key = key
        self.data = data


def read_track(buf, start, end):
    """The Track a Tracks element describes (its first entry of a kind the
    room plays), or None."""
    for ident, begin, stop in ebml.children(buf, start, end):
        if ident != ebml.TRACK_ENTRY:
            continue
        track = Track()
        for part, a, b in ebml.children(buf, begin, stop):
            if part == ebml.TRACK_TYPE:
                track.kind = _KINDS.get(ebml.uint(buf, a, b), "")
            elif part == ebml.CODEC_ID:
                track.codec = bytes(buf[a:min(b, a + 64)]).split(b"\0", 1)[0].decode("ascii", "replace")
            elif part == ebml.CODEC_PRIVATE:
                track.private = bytes(buf[a:b])
            elif part == ebml.DEFAULT_DURATION:
                track.frame_ns = ebml.uint(buf, a, b)
            elif part == ebml.VIDEO:
                shown = [0, 0]
                for inner, c, d in ebml.children(buf, a, b):
                    if inner == ebml.PIXEL_WIDTH:
                        track.width = ebml.uint(buf, c, d)
                    elif inner == ebml.PIXEL_HEIGHT:
                        track.height = ebml.uint(buf, c, d)
                    elif inner == ebml.DISPLAY_WIDTH:
                        shown[0] = ebml.uint(buf, c, d)
                    elif inner == ebml.DISPLAY_HEIGHT:
                        shown[1] = ebml.uint(buf, c, d)
                # in pixels or as a ratio (the unit says which): either way the two tell the shape
                if 0 < shown[0] < 1 << 24 and 0 < shown[1] < 1 << 24:
                    track.shape = (shown[0], shown[1])
            elif part == ebml.AUDIO:
                for inner, c, d in ebml.children(buf, a, b):
                    if inner == ebml.SAMPLING_FREQUENCY:
                        track.rate = ebml.real(buf, c, d)
                    elif inner == ebml.CHANNELS:
                        track.channels = ebml.uint(buf, c, d)
        if track.kind:
            return track
    return None


def _block(buf, start, end, cluster, scale, key):
    """The Block inside a (Simple)Block element's content."""
    _, taken = ebml.size(buf, start)             # the track's number: the stream has one track
    at = start + taken
    if at + 3 > end:
        raise Bad("block cut off")
    relative = int.from_bytes(buf[at:at + 2], "big", signed=True)
    flags = buf[at + 2]
    if flags & 0x06:
        raise Bad("laced block")                 # several frames in one block: VLC's muxer writes none
    if key is None:
        key = bool(flags & 0x80)
    moment = (cluster + relative) * scale // 1000000
    return Block(moment, key, bytes(buf[at + 3:end]))


class Reader:
    """Reads one stream piece by piece. feed(data) answers what became
    readable: a list of Track (once, first) and Block objects."""

    def __init__(self):
        self._held = bytearray()
        self._pos = 0                # how far into _held the reader has come
        self._skip = 0               # bytes still to pass over
        self._scale = 1000000        # nanoseconds one tick of the stream lasts
        self._cluster = 0            # the cluster's moment, in ticks
        self._began = False
        self.track = None

    def feed(self, data):
        found = []
        self._held += data
        while self._step(found):
            pass
        if self._pos > 65536:                    # let go of what was read
            del self._held[:self._pos]
            self._pos = 0
        return found

    def _step(self, found):
        """Read one element's head, or one whole element; False when more
        bytes are needed."""
        held, pos = self._held, self._pos
        left = len(held) - pos
        if self._skip:
            passed = min(self._skip, left)
            self._skip -= passed
            self._pos += passed
            return passed > 0 and self._skip == 0
        if left < ebml.HEAD_MAX and not self._head_fits(held, pos):
            return False
        ident, length, taken = ebml.head(held, pos)
        if not self._began:
            if ident != ebml.EBML:
                raise Bad("no Matroska")
            self._began = True
        begin = pos + taken
        if ident in (ebml.SEGMENT, ebml.CLUSTER):
            self._pos = begin                    # go inside, whatever its size says
            return True
        if length is None:
            raise Bad("element without a size")
        if ident not in _WHOLE:
            self._pos = begin
            self._skip = length
            return True
        if length > (BLOCK_MAX if ident in (ebml.SIMPLE_BLOCK, ebml.BLOCK_GROUP) else HEAD_MAX):
            raise Bad("element larger than the room reads")
        if len(held) - begin < length:
            return False
        end = begin + length
        if ident == ebml.INFO:
            for part, a, b in ebml.children(held, begin, end):
                if part == ebml.TIMESTAMP_SCALE:
                    self._scale = ebml.uint(held, a, b) or 1000000
        elif ident == ebml.TRACKS:
            if self.track is None:
                self.track = read_track(held, begin, end)
                if self.track is None:
                    raise Bad("no track the room plays")
                found.append(self.track)
        elif ident == ebml.CLUSTER_TIMESTAMP:
            self._cluster = ebml.uint(held, begin, end)
        elif ident == ebml.SIMPLE_BLOCK:
            found.append(_block(held, begin, end, self._cluster, self._scale, None))
        elif ident == ebml.BLOCK_GROUP:
            inside, key = None, True
            for part, a, b in ebml.children(held, begin, end):
                if part == ebml.BLOCK:
                    inside = (a, b)
                elif part == ebml.REFERENCE_BLOCK:
                    key = False                  # it needs another picture
            if inside is not None:
                found.append(_block(held, inside[0], inside[1], self._cluster, self._scale, key))
        self._pos = end
        return True

    @staticmethod
    def _head_fits(held, pos):
        """Whether a whole element head lies at `pos` although fewer than
        the longest head's bytes are left."""
        try:
            ebml.head(held, pos)
        except Bad:
            return False
        return True
