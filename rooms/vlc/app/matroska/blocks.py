# rooms/vlc/app/matroska/blocks.py — the blocks of one track of a Matroska
# film of the library, read straight from the file: the words of a subtitle
# track that lies inside the film (`read`), the pieces of a sound track the
# room hands a browser itself (`pieces`), and the moments of a track's
# blocks alone (`moments`: how many pictures a stretch of the film holds).
#
# A film is clusters of blocks, pictures and sound and subtitles mixed. To
# find the few blocks of one subtitle track, every block's head is looked
# at (a few bytes: which track, at which moment) and everything else is
# passed over unread, so a film of gigabytes is gone through by touching a
# small part of it. That still takes seconds, which is why the reading can
# begin anywhere (at the cluster a moment of the film lies in) and tells how
# far it has come.
#
# A block of sound often holds several pieces, one after the other with
# one moment for all of them ("laced": the block's head says how many and
# how long each is, in one of three ways). `pieces` takes such a block
# apart; a subtitle is never written so.
#
# The film came from the internet: a block that is larger than BLOCK_MOST,
# or that unpacks to more, is passed over, and a part that says what cannot
# be true ends the reading as Bad.

import zlib

from matroska import ebml
from matroska.ebml import Bad

BLOCK_MOST = 256 * 1024      # bytes of one subtitle block, also after unpacking
GROUP_MOST = 512 * 1024
GROUP_SMALL = 64 * 1024      # a group this small is read whole when its head does not tell whose it is
PEEK = 24                    # bytes of a block that tell whose it is
AHEAD = 2.0                  # seconds a picture can lie in the film before one that is shown ahead of it


def _unpack(track, data):
    """A block's bytes as they were before the film packed them, or None."""
    if track.packed is None:
        return data
    how, extra = track.packed
    if how == "strip":
        return extra + data
    try:
        unpacker = zlib.decompressobj()
        plain = unpacker.decompress(data, BLOCK_MOST)
    except zlib.error:
        return None
    return None if unpacker.unconsumed_tail else plain


def _whose(data):
    """(the number of the track a block belongs to, bytes its head takes)."""
    number, taken = ebml.size(data, 0)
    if number is None or len(data) < taken + 3:
        raise Bad("block head")
    return number, taken


def read(file, index, track, begin=None, end=None):
    """The blocks of `track` (an index.Track) between the places `begin` and
    `end` of the film (None: its first cluster, its end), as they come:
    (second it begins, seconds it lasts or None, its bytes, the place
    reached). Only whole clusters are read, so `begin` must be where a
    cluster lies (an entry of the index)."""
    for cluster, data, taken, lasts, place in _walk(file, index, track, begin, end):
        yield _made(index, track, cluster, data, taken, lasts, place)


def pieces(file, index, track, begin=None, end=None):
    """The pieces of sound of `track` from the place `begin` on, block by
    block: (second the block begins, [each piece's bytes], the place
    reached). A block that cannot be taken apart is passed over."""
    for cluster, data, taken, _, place in _walk(file, index, track, begin, end):
        relative = int.from_bytes(data[taken:taken + 2], "big", signed=True)
        try:
            found = _laced(data, taken + 2)
        except Bad:
            continue
        found = [_unpack(track, piece) for piece in found]
        if found and None not in found:
            yield (cluster + relative) * index.scale / 1e9, found, place


def moments(file, index, track, begin=None, until=None):
    """The second every block of `track` begins at, from the place `begin`
    on, in the order the blocks lie in the film (pictures stored ahead of
    their showing come ahead here too). Only each block's head is read.
    until: the film's second behind which the reading ends (a little
    beyond it, for the pictures stored ahead)."""
    for cluster, data, taken, _, _ in _walk(file, index, track, begin, None, whole=False):
        second = (cluster + int.from_bytes(data[taken:taken + 2], "big", signed=True)) * index.scale / 1e9
        if until is not None and cluster * index.scale / 1e9 > until + AHEAD:
            return
        yield second


def _laced(data, at):
    """The pieces of a block whose flags lie at `at` of `data`."""
    how = data[at] & 0x06
    body = bytes(data[at + 1:])
    if not how:
        return [body]
    if len(body) < 1:
        raise Bad("laced block cut off")
    count = body[0] + 1
    pos = 1
    sizes = []
    if how == 0x04:                              # all of one size
        if (len(body) - 1) % count:
            raise Bad("laced block")
        sizes = [(len(body) - 1) // count] * (count - 1)
    elif how == 0x02:                            # each size as a sum of bytes; 255 says "and more"
        for _ in range(count - 1):
            size = 0
            while True:
                if pos >= len(body):
                    raise Bad("laced block cut off")
                size += body[pos]
                pos += 1
                if body[pos - 1] != 255:
                    break
            sizes.append(size)
    else:                                        # the first size as a number, each next one as a difference
        for n in range(count - 1):
            value, used = ebml.size(body, pos)
            if value is None:
                raise Bad("laced block")
            pos += used
            if n:
                value = sizes[-1] + value - ((1 << (7 * used - 1)) - 1)
            sizes.append(value)
    found = []
    for size in sizes:
        if size < 0 or pos + size > len(body):
            raise Bad("laced block")
        found.append(body[pos:pos + size])
        pos += size
    found.append(body[pos:])
    return found


def _walk(file, index, track, begin, end, whole=True):
    """Every block of `track` between two places: (its cluster's moment in
    ticks, the block's bytes from its head on, bytes the track's number
    takes, ticks it lasts or None, the place reached). whole: False reads
    only the first bytes of each block (whose it is and when), whatever its
    size."""
    pos = index.first if begin is None else begin
    stop = index.end if end is None else min(end, index.end)
    cluster = 0
    inside = None                # where the cluster that is being read ends, when known
    while pos < stop:
        found = file.head(pos)
        if found is None:
            return
        ident, size, at = found
        if ident == ebml.CLUSTER:
            inside = None if size is None else at + size
            pos = at
            continue
        if size is None:
            raise Bad("part without a size")
        after = at + size
        if inside is not None and pos >= inside:
            inside = None
        if ident == ebml.CLUSTER_TIMESTAMP:
            data = file.exactly(at, size, 8)
            cluster = ebml.uint(data, 0, len(data))
        elif ident == ebml.SIMPLE_BLOCK:
            head = file.read(at, min(size, PEEK))
            number, taken = _whose(head)
            if number == track.number and not whole:
                yield cluster, head, taken, None, after
            elif number == track.number and size <= BLOCK_MOST:
                data = file.exactly(at, size, BLOCK_MOST)
                yield cluster, data, taken, None, after
        elif ident == ebml.BLOCK_GROUP:
            # a group is a block with what belongs to it (how long it lasts).
            # When it begins with its block, the block's head tells whose it
            # is; a small group that begins otherwise is read whole to see
            head = file.read(at, min(size, PEEK))
            whose = _first_block(head)
            if not whole:
                if whose == track.number:        # a group that begins with its block, as every writer makes it
                    inner = ebml.head(head, 0)[2]
                    yield cluster, head[inner:], _whose(head[inner:])[1], None, after
            elif size <= GROUP_MOST and (whose == track.number or (whose is None and size <= GROUP_SMALL)):
                data = file.exactly(at, size, GROUP_MOST)
                block, lasts = None, None
                for part, a, b in ebml.children(data):
                    if part == ebml.BLOCK:
                        block = (a, b)
                    elif part == ebml.BLOCK_DURATION:
                        lasts = ebml.uint(data, a, b)
                if block is not None and block[1] - block[0] <= BLOCK_MOST:
                    payload = data[block[0]:block[1]]
                    number, taken = _whose(payload)
                    if number == track.number:
                        yield cluster, payload, taken, lasts, after
        pos = after


def _first_block(head):
    """The track of the block a group begins with; None when the group
    begins with something else; -1 when its head cannot be read."""
    try:
        ident, _, taken = ebml.head(head, 0)
        if ident != ebml.BLOCK:
            return None
        return _whose(head[taken:])[0]
    except Bad:
        return -1


def _made(index, track, cluster, data, taken, lasts, place):
    relative = int.from_bytes(data[taken:taken + 2], "big", signed=True)
    if data[taken + 2] & 0x06:
        payload = None           # several pieces laced into one block: no subtitle is written so
    else:
        payload = _unpack(track, bytes(data[taken + 3:]))
    second = (cluster + relative) * index.scale / 1e9
    length = None if lasts is None else lasts * index.scale / 1e9
    return second, length, payload, place
