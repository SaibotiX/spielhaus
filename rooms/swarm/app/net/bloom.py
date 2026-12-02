# rooms/swarm/app/net/bloom.py — the DHT's own count of a torrent's seeds
# and peers (BEP 33): every node that keeps a torrent's peers also keeps two
# small filters, one of the peers that said they hold everything and one of
# the others, and hands them out on request. Filters of several nodes are
# laid over each other; the number of bits still empty says roughly how many
# different addresses went in. bitmagnet takes this number from the one node
# it happened to ask, once, and shows it as "seeders" from then on.

import math

BYTES = 256
BITS = BYTES * 8
HASHES = 2


def merge(into, other):
    """Lay `other` (256 bytes) over `into` (a bytearray, or None for the first)."""
    if not isinstance(other, bytes) or len(other) != BYTES:
        return into
    if into is None:
        return bytearray(other)
    for index in range(BYTES):
        into[index] |= other[index]
    return into


def estimate(filter_bytes):
    """How many addresses the filter holds, roughly; None without a filter."""
    if filter_bytes is None:
        return None
    empty = BITS - sum(bin(byte).count("1") for byte in filter_bytes)
    if empty >= BITS:
        return 0
    empty = max(empty, 1)                           # a full filter: more than it can count
    return int(round(math.log(empty / BITS) / (HASHES * math.log(1 - 1 / BITS))))
