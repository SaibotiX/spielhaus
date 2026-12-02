# rooms/swarm/app/net/pieces.py — does a peer hold the whole torrent? Read
# off what it says it has, without the torrent's own list of pieces (the
# index does not keep that list: it would be most of the database).
#
# A peer names its pieces in a field of bits, one per piece, padded with
# empty bits to a whole byte. How many pieces there are follows from the
# torrent's size and the size of one piece, which is a power of two in
# almost every torrent: only one power of two gives a number of pieces that
# fits the field's length. With that number the answer is exact. Where no
# power of two fits (an odd piece size) or several do (a torrent of very
# few pieces), the answer is "complete" only when the field is full up to a
# point and empty after it, and it is marked as assumed.

PIECE_SIZES = tuple(1 << power for power in range(14, 29))      # 16 KiB to 256 MiB


def candidates(total_size, field_bytes):
    """The numbers of pieces that fit a torrent of this size and a field of
    this many bytes."""
    if total_size <= 0 or field_bytes <= 0:
        return []
    low, high = 8 * (field_bytes - 1), 8 * field_bytes
    found = []
    for size in PIECE_SIZES:
        count = -(-total_size // size)
        if low < count <= high and count not in found:
            found.append(count)
    return found


def _ones(field, count):
    """How many of the first `count` bits are set."""
    whole, rest = divmod(count, 8)
    total = sum(bin(byte).count("1") for byte in field[:whole])
    if rest and whole < len(field):
        total += bin(field[whole] >> (8 - rest)).count("1")
    return total


def _leading(field):
    """The length of the run of set bits the field begins with, and whether
    nothing is set after it."""
    run = 0
    for index, byte in enumerate(field):
        if byte == 0xFF:
            run += 8
            continue
        lead = 8 - (byte ^ 0xFF).bit_length()
        clean = (byte << lead) & 0xFF == 0 and not any(field[index + 1:])
        return run + lead, clean
    return run, True


def judge(field, total_size):
    """(complete, share held, pieces, assumed) for one field of bits.
    `pieces` is None when the number of pieces could not be told."""
    if not field:
        return False, 0.0, None, False
    fits = candidates(total_size, len(field))
    if len(fits) == 1:
        count = fits[0]
        held = _ones(field, count)
        return held == count, held / count, count, False
    run, clean = _leading(field)
    if fits:                                            # a torrent of very few pieces
        if clean and run in fits:
            return True, 1.0, run, True
        count = max(fits)
        return False, min(1.0, _ones(field, count) / count), count, True
    spare = 8 * len(field) - run
    if clean and 0 <= spare < 8 and run > 0:            # an odd piece size: full up to the padding
        return True, 1.0, run, True
    return False, sum(bin(byte).count("1") for byte in field) / (8 * len(field)), None, True


def with_haves(field, haves):
    """The field with the single pieces a peer named afterwards set in it."""
    if not haves or not field:
        return field
    merged = bytearray(field)
    for piece in haves:
        if 0 <= piece < 8 * len(merged):
            merged[piece >> 3] |= 0x80 >> (piece & 7)
    return bytes(merged)


def union(fields):
    """All fields of one length laid over each other (the most common
    length wins; a peer that lies about the length is left out)."""
    by_length = {}
    for field in fields:
        if field:
            by_length.setdefault(len(field), []).append(field)
    if not by_length:
        return b""
    group = max(by_length.values(), key=len)
    merged = bytearray(group[0])
    for field in group[1:]:
        for index, byte in enumerate(field):
            merged[index] |= byte
    return bytes(merged)
