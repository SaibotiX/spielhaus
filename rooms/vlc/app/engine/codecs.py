# rooms/vlc/app/engine/codecs.py — the kinds of picture and sound the room
# can pass on to a browser, and how a browser is told which one it is.
#
# VLC names a track the Matroska way (V_MPEG4/ISO/AVC) and hands along what
# a decoder needs to begin (the track's "private" bytes). A browser wants
# the same as an MP4 sample entry (avc1 with an avcC box) and asks, before
# it takes a single byte, whether it can play a codec named by a string
# such as avc1.64001f (RFC 6381). Both are made here from the private bytes.
# A track of any other kind is Unsupported: the room then lets VLC convert.
#
# The private bytes come out of VLC, which read them from a film: they are
# checked for the few bytes that are read here and otherwise passed on
# untouched, into a box only a browser's decoder looks at.
#
# One kind of sound is also handed on as it lies in a film, without VLC:
# Opus (engine/session.py says when). A browser wants its head rewritten
# (the same few numbers in another order), and how long each piece lasts,
# which the piece's first byte says.

import struct

AVC, HEVC, AV1, AAC, OPUS = "V_MPEG4/ISO/AVC", "V_MPEGH/ISO/HEVC", "V_AV1", "A_AAC", "A_OPUS"
PRIVATE_MAX = 1024 * 1024
OPUS_RATE = 48000            # the clock of every Opus sound, whatever it was recorded at


class Unsupported(Exception):
    """A kind of track the room does not pass on as it is."""


class Kind:
    """One track's kind. entry: the MP4 sample entry's name; config: the
    name of the box that holds `private`; name: the codec string a browser
    is asked with; video: whether it is picture; channels: how many a sound
    has, where its head says so (else 0)."""

    __slots__ = ("entry", "config", "private", "name", "video", "channels")

    def __init__(self, entry, config, private, name, video, channels=0):
        self.entry = entry
        self.config = config
        self.private = private
        self.name = name
        self.video = video
        self.channels = channels


def _avc(private):
    if len(private) < 7 or private[0] != 1:
        raise Unsupported("avc")
    return Kind(b"avc1", b"avcC", private, "avc1.%02x%02x%02x" % (private[1], private[2], private[3]),
                True)


def _hevc(private):
    if len(private) < 23 or private[0] != 1:
        raise Unsupported("hevc")
    first = private[1]
    space = ("", "A", "B", "C")[first >> 6]
    tier = "H" if first & 0x20 else "L"
    # the 32 compatibility flags are written with their bits in reverse order
    compat = int("{:032b}".format(int.from_bytes(private[2:6], "big"))[::-1], 2)
    constraints = bytearray(private[6:12])
    while constraints and constraints[-1] == 0:
        constraints.pop()
    name = "hvc1.%s%d.%x.%s%d" % (space, first & 0x1f, compat, tier, private[12])
    name += "".join(".%x" % byte for byte in constraints)
    return Kind(b"hvc1", b"hvcC", private, name, True)


def _av1(private):
    if len(private) < 4 or private[0] != 0x81:
        raise Unsupported("av1")
    profile, level = private[1] >> 5, private[1] & 0x1f
    flags = private[2]
    tier = "H" if flags & 0x80 else "M"
    depth = 8
    if flags & 0x40:
        depth = 12 if (profile == 2 and flags & 0x20) else 10
    return Kind(b"av01", b"av1C", private, "av01.%d.%02d%s.%02d" % (profile, level, tier, depth), True)


def _aac(private):
    if len(private) < 2:
        raise Unsupported("aac")
    kind = private[0] >> 3
    if kind == 31:
        kind = 32 + (((private[0] & 0x07) << 3) | (private[1] >> 5))
    return Kind(b"mp4a", b"esds", private, "mp4a.40.%d" % kind, False)


def _opus(private):
    """Matroska keeps the head an Opus file begins with ("OpusHead", its
    numbers written the small end first); MP4 keeps the same numbers the
    large end first, without the name."""
    if len(private) < 19 or private[:8] != b"OpusHead" or not 1 <= private[9] <= 8:
        raise Unsupported("opus")
    channels = private[9]
    skip, rate, gain = struct.unpack("<HIh", private[10:18])
    family = private[18]
    body = struct.pack(">BBHIhB", 0, channels, skip, rate, gain, family)
    if family:
        table = private[19:21 + channels]
        if len(table) != 2 + channels:
            raise Unsupported("opus")
        body += table
    elif channels > 2:
        raise Unsupported("opus")
    return Kind(b"Opus", b"dOps", body, "opus", False, channels)


_KINDS = {AVC: _avc, HEVC: _hevc, AV1: _av1, AAC: _aac, OPUS: _opus}
_OPUS_STEPS = (480, 960, 1920, 2880) * 3 + (480, 960) * 2 + (120, 240, 480, 960) * 4


def opus_lasts(piece):
    """How many ticks of OPUS_RATE one piece of Opus sound lasts, read off
    its first byte (and its second, when that counts the frames in it); 0
    for a piece that says nothing true."""
    if not piece:
        return 0
    frames = (1, 2, 2, 0)[piece[0] & 3]
    if not frames:
        if len(piece) < 2:
            return 0
        frames = piece[1] & 0x3f
    lasts = frames * _OPUS_STEPS[piece[0] >> 3]
    return lasts if 0 < lasts <= 5760 else 0     # no piece is longer than 120 ms


def kind_of(codec, private):
    """The Kind of a track VLC names `codec`, or Unsupported."""
    make = _KINDS.get(codec)
    if make is None or len(private) > PRIVATE_MAX:
        raise Unsupported(codec[:40])
    return make(bytes(private))


def av1_key(data):
    """Whether an AV1 picture can be shown without any other: it carries the
    film's sequence header, which encoders write before such a picture and
    nowhere else. (What VLC says about AV1 pictures cannot be relied on:
    it calls every other one a key picture.)"""
    pos, end = 0, len(data)
    for _ in range(64):
        if pos >= end:
            return False
        first = data[pos]
        kind = (first >> 3) & 0x0f
        pos += 2 if first & 0x04 else 1
        if kind == 1:
            return True
        if not first & 0x02:
            return False                         # no size: this part reaches to the end
        length = shift = 0
        while True:                              # the size, seven bits a byte
            if pos >= end or shift > 28:
                return False
            byte = data[pos]
            pos += 1
            length |= (byte & 0x7f) << shift
            shift += 7
            if not byte & 0x80:
                break
        pos += length
    return False
