# rooms/vlc/app/engine/fmp4.py — writes what a browser's player takes piece
# by piece: fragmented MP4, one track to a stream.
#
# A page that plays through the browser's Media Source first hands it an
# opening piece that describes the track (init), then pieces of pictures or
# sound in any number (segment). Each segment says at which moment of the
# film its first sample is decoded and, sample by sample, how long it lasts,
# how large it is, whether it needs others, and how much later than it is
# decoded it is shown. The moments are the film's own, counted in the
# track's ticks (track.scale to the second), so the page's player shows the
# film's time without any reckoning of its own.
#
# Only what a browser needs is written: no index, no table of a finished
# file. The numbers that reach these boxes are the room's own (engine/
# timeline.py made them); the samples' bytes pass through untouched.

import math
import struct

KEY = 0x02000000             # a sample that needs no other
OTHER = 0x01010000           # one that does, and at which playing cannot begin
_MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


class Described:
    """A track as it is written: kind (engine/codecs.Kind), scale (ticks a
    second), and for a picture width and height in pixels and the shape it
    is to be shown as ((width, height) in any unit, or None for square
    pixels), for sound rate and channels."""

    def __init__(self, kind, scale, width=0, height=0, rate=0, channels=0, shape=None):
        self.kind = kind
        self.scale = scale
        self.width = width
        self.height = height
        self.rate = rate
        self.channels = channels
        self.shape = shape

    def pixel(self):
        """(how wide, how high) one pixel is, in lowest terms: (1, 1) for
        square pixels. A film can store its picture narrower or flatter
        than it is shown (a DVD does; so does a picture VLC made smaller in
        one direction only), and a browser shows it squashed unless told."""
        if not self.shape or not self.width or not self.height:
            return 1, 1
        wide, high = self.shape[0] * self.height, self.shape[1] * self.width
        common = math.gcd(wide, high)
        wide, high = wide // common, high // common
        # a ratio within a hundredth of square is the rounding of whoever wrote it
        if abs(wide - high) * 100 <= high or max(wide, high) >= 1 << 16:
            return 1, 1
        return wide, high

    def shown(self):
        """(width, height) in pixels the picture is shown as."""
        wide, high = self.pixel()
        if wide >= high:
            return (self.width * wide + high // 2) // high, self.height
        return self.width, (self.height * high + wide // 2) // wide

    @property
    def mime(self):
        """What the page asks its browser with, and names the stream by."""
        return '%s/mp4; codecs="%s"' % ("video" if self.kind.video else "audio", self.kind.name)


class Sample:
    """One picture or one piece of sound. decode, shown: moments of the
    film in the track's ticks; lasts: ticks until the next is decoded."""

    __slots__ = ("decode", "shown", "lasts", "key", "data")

    def __init__(self, decode, shown, lasts, key, data):
        self.decode = decode
        self.shown = shown
        self.lasts = lasts
        self.key = key
        self.data = data


def _box(name, *parts):
    body = b"".join(parts)
    return struct.pack(">I4s", 8 + len(body), name) + body


def _full(name, version, flags, *parts):
    return _box(name, struct.pack(">I", (version << 24) | flags), *parts)


def _descriptor(tag, body):
    """An MPEG-4 descriptor: its tag, its length in the long form, its body."""
    length = len(body)
    return bytes((tag, 0x80 | (length >> 21) & 0x7f, 0x80 | (length >> 14) & 0x7f,
                  0x80 | (length >> 7) & 0x7f, length & 0x7f)) + body


def _entry(track):
    kind = track.kind
    if kind.video:
        head = struct.pack(">6xH16xHHII4xH32xHh", 1, track.width & 0xffff, track.height & 0xffff,
                           0x00480000, 0x00480000, 1, 0x0018, -1)
        pixel = track.pixel()
        shape = _box(b"pasp", struct.pack(">II", *pixel)) if pixel != (1, 1) else b""
        return _box(kind.entry, head, _box(kind.config, kind.private), shape)
    rate = int(track.rate)
    head = struct.pack(">6xH8xHH4xI", 1, track.channels or 2, 16, (rate if rate < 65536 else 0) << 16)
    if kind.config != b"esds":
        return _box(kind.entry, head, _box(kind.config, kind.private))      # Opus: its head as it is
    config = _descriptor(0x05, kind.private)
    decoder = _descriptor(0x04, struct.pack(">BB3xII", 0x40, 0x15, 0, 0) + config)
    stream = _descriptor(0x03, struct.pack(">HB", 1, 0) + decoder + _descriptor(0x06, b"\x02"))
    return _box(kind.entry, head, _full(kind.config, 0, 0, stream))


def init(track):
    """The opening piece for `track`."""
    video = track.kind.video
    table = _box(b"stbl",
                 _full(b"stsd", 0, 0, struct.pack(">I", 1), _entry(track)),
                 _full(b"stts", 0, 0, struct.pack(">I", 0)),
                 _full(b"stsc", 0, 0, struct.pack(">I", 0)),
                 _full(b"stsz", 0, 0, struct.pack(">II", 0, 0)),
                 _full(b"stco", 0, 0, struct.pack(">I", 0)))
    media_head = (_full(b"vmhd", 0, 1, struct.pack(">4H", 0, 0, 0, 0)) if video
                  else _full(b"smhd", 0, 0, struct.pack(">HH", 0, 0)))
    data = _box(b"dinf", _full(b"dref", 0, 0, struct.pack(">I", 1), _full(b"url ", 0, 1)))
    media = _box(b"mdia",
                 _full(b"mdhd", 0, 0, struct.pack(">IIIIHH", 0, 0, track.scale, 0, 0x55c4, 0)),
                 _full(b"hdlr", 0, 0, struct.pack(">I4s12x", 0, b"vide" if video else b"soun"),
                       b"Spielhaus\0"),
                 _box(b"minf", media_head, data, table))
    shown = track.shown() if video else (0, 0)
    head = struct.pack(">III4xI8xHHH2x", 0, 0, 1, 0, 0, 0, 0 if video else 0x0100) + _MATRIX \
        + struct.pack(">II", (shown[0] & 0xffff) << 16, (shown[1] & 0xffff) << 16)
    movie_head = struct.pack(">IIIIIH10x", 0, 0, 1000, 0, 0x00010000, 0x0100) + _MATRIX \
        + struct.pack(">24xI", 2)
    return _box(b"ftyp", b"iso5", struct.pack(">I", 512), b"iso5iso6mp41") + _box(
        b"moov",
        _full(b"mvhd", 0, 0, movie_head),
        _box(b"trak", _full(b"tkhd", 0, 3, head), media),
        _box(b"mvex", _full(b"trex", 0, 0, struct.pack(">IIIII", 1, 1, 0, 0, 0))))


def segment(track, number, samples):
    """One piece: `samples` (Sample objects, in the order they are decoded;
    at least one) as the `number`-th piece of the stream."""
    video = track.kind.video
    flags = 0x000701 | (0x000800 if video else 0)
    rows = []
    for sample in samples:
        rows.append(struct.pack(">III", sample.lasts, len(sample.data), KEY if sample.key else OTHER))
        if video:
            rows.append(struct.pack(">I", sample.shown - sample.decode))
    run_size = 8 + 4 + 8 + sum(len(row) for row in rows)
    fragment_size = 8 + 16 + 20 + run_size
    whole = 8 + 16 + fragment_size
    run = _full(b"trun", 0, flags, struct.pack(">Ii", len(samples), whole + 8), *rows)
    fragment = _box(b"traf",
                    _full(b"tfhd", 0, 0x020000, struct.pack(">I", 1)),
                    _full(b"tfdt", 1, 0, struct.pack(">Q", samples[0].decode)),
                    run)
    moof = _box(b"moof", _full(b"mfhd", 0, 0, struct.pack(">I", number)), fragment)
    payload = b"".join(sample.data for sample in samples)
    return moof + struct.pack(">I4s", 8 + len(payload), b"mdat") + payload
