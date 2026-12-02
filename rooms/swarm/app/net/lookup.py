# rooms/swarm/app/net/lookup.py — asks the DHT who has a torrent: the walk
# towards the nodes nearest to its hash, collecting the peers they name and
# their own counts of seeds and peers (BEP 33, bloom.py).
#
# This is the question a download client asks when it is handed a magnet
# link, asked properly: of the nodes nearest to the hash, several, not of
# one node that happened to pass by (which is all bitmagnet does for its
# "seeders" number). The walk ends when the eight nearest nodes it knows
# have all been asked, when it has asked `max_asked` nodes, or when its time
# is up. A walk in which fewer than three nodes answered says nothing about
# the torrent (the tunnel was down, the table empty): `credible` is False
# then, and no verdict is written from it.

import asyncio
import time

from net import addr as addrmod
from net import bloom
from net.krpc import NoAnswer

NEAREST = 8
CREDIBLE_ANSWERS = 3


class Found:
    """What one walk brought back."""

    def __init__(self):
        self.peers = {}                    # (address, port) -> True, in the order found
        self.seed_filter = None
        self.peer_filter = None
        self.asked = 0
        self.answered = 0

    @property
    def credible(self):
        return self.answered >= CREDIBLE_ANSWERS


async def get_peers(dht, info_hash, parallel=4, max_asked=40, want_peers=80, seconds=6.0):
    """Walk towards `info_hash` (20 bytes)."""
    found = Found()
    goal = int.from_bytes(info_hash, "big")
    known = {address: distance for distance, address in dht.table.closest(info_hash, 24)}
    asked, flying = set(), {}
    deadline = time.monotonic() + seconds

    def next_addresses():
        nearest = sorted(known, key=known.get)[:NEAREST]
        open_ones = [address for address in nearest if address not in asked]
        if not open_ones and not flying:
            return []
        rest = [address for address in sorted(known, key=known.get) if address not in asked]
        return (open_ones + [address for address in rest if address not in open_ones])[:parallel - len(flying)]

    async def one(address):
        return address, await dht.ask(address, b"get_peers", {b"info_hash": info_hash, b"scrape": 1},
                                      timeout=min(2.0, max(0.2, deadline - time.monotonic())))

    while time.monotonic() < deadline and found.asked < max_asked:
        for address in next_addresses():
            if found.asked >= max_asked:
                break
            asked.add(address)
            found.asked += 1
            flying[asyncio.ensure_future(one(address))] = address
        if not flying:
            break
        done, _ = await asyncio.wait(flying, timeout=max(0.05, deadline - time.monotonic()),
                                     return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            del flying[task]
            try:
                _address, answer = task.result()
            except (NoAnswer, asyncio.CancelledError):
                continue
            found.answered += 1
            for node_id, address in addrmod.nodes(answer.get(b"nodes")):
                known.setdefault(address, int.from_bytes(node_id, "big") ^ goal)
            for peer in addrmod.peers(answer.get(b"values")):
                if len(found.peers) < 4 * want_peers:
                    found.peers.setdefault(peer, True)
            found.seed_filter = bloom.merge(found.seed_filter, answer.get(b"BFsd"))
            found.peer_filter = bloom.merge(found.peer_filter, answer.get(b"BFpe"))
        if len(found.peers) >= want_peers and found.credible:
            break
    for task in flying:
        task.cancel()
    if flying:
        await asyncio.gather(*flying, return_exceptions=True)
    return found
