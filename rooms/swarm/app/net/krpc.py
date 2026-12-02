# rooms/swarm/app/net/krpc.py — the prober's node in the BitTorrent DHT: it
# asks, and never answers.
#
# One UDP socket. A question is a small bencoded dictionary with a number of
# its own; the answer that carries the same number from the same address is
# its answer, anything else is dropped. The node marks every question as
# read-only (BEP 43), so that other nodes do not put it into their tables:
# behind the VPN nobody could reach it anyway, and it has nothing to offer.
# It never announces a torrent: the prober is no peer.
#
# The table is the set of nodes that answered lately, a few thousand at
# most. It is only ever filled from answers, and only with addresses of the
# open internet (addr.py).

import asyncio
import os
import random
import time

from net import addr as addrmod
from net import bencode

BOOTSTRAP = (("router.bittorrent.com", 6881), ("dht.transmissionbt.com", 6881),
             ("router.utorrent.com", 6881), ("dht.libtorrent.org", 25401))
TABLE_MAX = 4000
MAX_DATAGRAM = 4096


class NoAnswer(Exception):
    """The node did not answer in time, or answered with an error."""


class Table:
    """The nodes that answered lately: address -> [id as a number, last seen, misses]."""

    def __init__(self, limit=TABLE_MAX):
        self._nodes = {}
        self._limit = limit

    def __len__(self):
        return len(self._nodes)

    def seen(self, node_id, address):
        if len(node_id) != 20:
            return
        if address not in self._nodes and len(self._nodes) >= self._limit:
            oldest = min(self._nodes, key=lambda key: self._nodes[key][1])
            del self._nodes[oldest]
        self._nodes[address] = [int.from_bytes(node_id, "big"), time.monotonic(), 0]

    def missed(self, address):
        entry = self._nodes.get(address)
        if entry is not None:
            entry[2] += 1
            if entry[2] >= 2:
                del self._nodes[address]

    def closest(self, target, count):
        """[(distance, address)] of the `count` nodes nearest to `target` (20 bytes)."""
        goal = int.from_bytes(target, "big")
        ranked = sorted((entry[0] ^ goal, address) for address, entry in self._nodes.items())
        return ranked[:count]

    def sample(self, count):
        keys = list(self._nodes)
        return random.sample(keys, min(count, len(keys)))


class Dht(asyncio.DatagramProtocol):
    """The socket, the questions in flight and the table."""

    def __init__(self):
        self.node_id = os.urandom(20)
        self.table = Table()
        self.sent = 0
        self.answered = 0
        self._transport = None
        self._waiting = {}                 # (number, address) -> future
        self._number = random.randrange(65536)

    async def start(self, port=0):
        loop = asyncio.get_running_loop()
        self._transport, _ = await loop.create_datagram_endpoint(lambda: self, local_addr=("0.0.0.0", port))

    def close(self):
        if self._transport is not None:
            self._transport.close()

    # --- asyncio's side -------------------------------------------------------------
    def datagram_received(self, data, address):
        if len(data) > MAX_DATAGRAM:
            return
        try:
            message = bencode.decode(data, max_depth=4, max_items=600)
        except bencode.BadBencode:
            return
        if not isinstance(message, dict):
            return
        number, kind = message.get(b"t"), message.get(b"y")
        if not isinstance(number, bytes) or kind not in (b"r", b"e"):
            return                         # a question to this node, or nonsense: never answered
        waiting = self._waiting.pop((number, address), None)
        if waiting is None or waiting.done():
            return
        answer = message.get(b"r")
        if kind == b"r" and isinstance(answer, dict) and isinstance(answer.get(b"id"), bytes):
            self.answered += 1
            self.table.seen(answer[b"id"], address)
            waiting.set_result(answer)
        else:
            waiting.set_exception(NoAnswer())

    def error_received(self, exc):
        return                             # an unreachable port: the question times out

    # --- asking -----------------------------------------------------------------------
    async def ask(self, address, question, arguments, timeout=2.0):
        """The answer's dictionary; NoAnswer when none came."""
        if self._transport is None or not addrmod.global_text(address[0]):
            raise NoAnswer()
        self._number = (self._number + 1) % 65536
        number = self._number.to_bytes(2, "big")
        future = asyncio.get_running_loop().create_future()
        self._waiting[(number, address)] = future
        body = dict(arguments)
        body[b"id"] = self.node_id
        try:
            self._transport.sendto(bencode.encode({b"t": number, b"y": b"q", b"q": question,
                                                   b"a": body, b"ro": 1}), address)
            self.sent += 1
            return await asyncio.wait_for(future, timeout)
        except (asyncio.TimeoutError, OSError):
            self.table.missed(address)
            raise NoAnswer()
        finally:
            self._waiting.pop((number, address), None)

    async def find_node(self, address, target):
        """Ask one node for the nodes near `target`; they come back filtered."""
        answer = await self.ask(address, b"find_node", {b"target": target})
        return addrmod.nodes(answer.get(b"nodes"))

    async def bootstrap(self, hosts=BOOTSTRAP, want=200, rounds=12):
        """Fill the table from the well-known routers; True when it holds nodes."""
        loop = asyncio.get_running_loop()
        fringe = []
        for host, port in hosts:
            try:
                found = await loop.getaddrinfo(host, port, family=2, type=2)
            except OSError:
                continue
            fringe += [(info[4][0], port) for info in found[:2] if addrmod.global_text(info[4][0])]
        for _ in range(rounds):
            if len(self.table) >= want or not fringe:
                break
            asked, fringe = fringe[:16], fringe[16:]
            results = await asyncio.gather(*(self.find_node(address, os.urandom(20)) for address in asked),
                                           return_exceptions=True)
            for result in results:
                if isinstance(result, list):
                    fringe += [address for _node, address in result]
            random.shuffle(fringe)
        return len(self.table) > 0

    async def refresh(self):
        """One walk towards a random point, to keep the table fresh."""
        nodes = self.table.sample(8)
        if not nodes:
            return await self.bootstrap()
        target = os.urandom(20)
        results = await asyncio.gather(*(self.find_node(address, target) for address in nodes),
                                       return_exceptions=True)
        fresh = [address for result in results if isinstance(result, list) for _node, address in result]
        await asyncio.gather(*(self.find_node(address, target) for address in fresh[:16]),
                             return_exceptions=True)
        return len(self.table) > 0
