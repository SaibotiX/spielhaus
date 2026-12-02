# rooms/swarm/app/net/check.py — one torrent's check from beginning to end:
# ask the DHT who has it (lookup.py), call some of the peers it names
# (peerwire.py), and say in numbers what was seen.
#
# The answer holds counts and shares, never an address:
#   ok           False when the DHT walk itself said nothing (too few nodes
#                answered): no verdict may be made of it
#   peers_found  how many peers the DHT named
#   tried        how many of them were called
#   connected    how many answered the greeting with this torrent's hash
#   refused      how many hung up on the greeting
#   seeds        how many of those hold every piece
#   best_have    the largest share of the torrent one peer holds
#   union_have   the share all called peers hold together
#   pieces       the number of pieces, when it could be told
#   dht_seeds, dht_peers   the DHT's own rough counts
#   took_ms      how long the check took
# The calls end as soon as a peer with every piece was found and the calls
# still open had a second to finish: one seed makes the torrent alive, so
# `seeds` counts at least the seeds there are, not all of them.

import asyncio
import random
import time

from net import bloom
from net import lookup
from net import peerwire
from net import pieces


async def run(dht, info_hash, total_size, peer_id, slots, peers_wanted=10, walk_seconds=6.0):
    """Check one torrent. `slots` is the semaphore all calls of the prober share."""
    began = time.monotonic()
    found = await lookup.get_peers(dht, info_hash, seconds=walk_seconds)
    result = {"ok": found.credible, "peers_found": min(len(found.peers), 30000),
              "tried": 0, "connected": 0, "refused": 0, "seeds": 0, "best_have": None,
              "union_have": None, "pieces": None,
              "dht_seeds": bloom.estimate(found.seed_filter), "dht_peers": bloom.estimate(found.peer_filter)}
    chosen = list(found.peers)
    random.shuffle(chosen)
    chosen = chosen[:peers_wanted]
    fields, seed_seen = [], asyncio.Event()

    async def one(address):
        async with slots:
            if seed_seen.is_set():
                return None
            return await peerwire.call(address, info_hash, peer_id)

    tasks = [asyncio.ensure_future(one(address)) for address in chosen]
    pending = set(tasks)
    grace = None
    while pending:
        timeout = None if grace is None else max(0.0, grace - time.monotonic())
        done, pending = await asyncio.wait(pending, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        if not done:
            break                                          # the second after the first seed is over
        for task in done:
            seen = task.result() if not task.cancelled() and task.exception() is None else None
            if seen is None:
                continue
            result["tried"] += 1
            result["refused"] += 1 if seen.refused else 0
            if not seen.greeted:
                continue
            result["connected"] += 1
            if seen.have_all:
                complete, share, count = True, 1.0, None
            else:
                field = pieces.with_haves(seen.field, seen.haves)
                complete, share, count, _assumed = pieces.judge(field, total_size)
                if field:
                    fields.append(field)
            if count is not None:
                result["pieces"] = count
            if result["best_have"] is None or share > result["best_have"]:
                result["best_have"] = round(share, 4)
            if complete:
                result["seeds"] += 1
                seed_seen.set()
                if grace is None:
                    grace = time.monotonic() + 1.0
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    if result["seeds"]:
        result["union_have"] = 1.0
    elif fields:
        result["union_have"] = round(pieces.judge(pieces.union(fields), total_size)[1], 4)
    result["took_ms"] = int((time.monotonic() - began) * 1000)
    return result
