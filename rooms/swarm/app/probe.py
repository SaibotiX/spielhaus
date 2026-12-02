# rooms/swarm/app/probe.py — the prober's start: the second of the room's
# two programs, the one that talks to strangers.
#
# It fetches work at the door (quality/door.py), checks every torrent it is
# given (net/check.py: ask the DHT who has it, call some of those peers,
# listen to what they hold) and hands the numbers back. It holds no secret,
# opens no database and writes no file but its own heartbeat; it downloads
# and offers nothing, and it never announces itself for a torrent.
#
# Started in the container as `python3 -B -E -s /app/probe.py`. The
# environment, read once (all optional):
#   SWARM_DOOR             the door's socket file (/door/door.sock)
#   SWARM_PROBE_PORT       the UDP port of its DHT node (3336)
#   SWARM_PROBE_CHECKS     how many torrents are checked at the same time (24)
#   SWARM_PROBE_PEERS      how many peers of one torrent are called (10)
#   SWARM_PROBE_CALLS      how many calls are open at the same time in all (160)
#   SWARM_PROBE_BOOTSTRAP  other routers than the DHT's well-known ones, as
#                          host:port,host:port (tools/trial.py names its own
#                          addresses here)
# `probe.py --check 127.0.0.1:9999` is the container's health check: the
# tunnel's probe at that address answers and the heartbeat is young. The
# log holds counts and error classes only: never an address, a hash or a
# name.

import asyncio
import json
import os
import sys
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from net import check as checkmod
from net import krpc

HEARTBEAT = "/tmp/swarm-probe.alive"
HEARTBEAT_MAX_AGE = 120
MAX_LINE = 2 * 1024 * 1024


def log(text):
    print("swarm-probe: %s" % text, flush=True)


def number(env, name, default, low, high):
    text = env.get(name, "")
    return min(high, max(low, int(text))) if text.isdigit() else default


def routers(text):
    """[(host, port)] of SWARM_PROBE_BOOTSTRAP, or the DHT's own."""
    found = []
    for part in text.split(","):
        host, _, port = part.strip().rpartition(":")
        if host and port.isdigit() and 0 < int(port) < 65536:
            found.append((host, int(port)))
    return tuple(found) or krpc.BOOTSTRAP


class DoorClient:
    """One line out, one line in."""

    def __init__(self, path):
        self._path = path
        self._reader = self._writer = None

    async def call(self, message):
        """The door's answer, or None when the door is not there."""
        try:
            if self._writer is None:
                self._reader, self._writer = await asyncio.open_unix_connection(self._path, limit=MAX_LINE)
            self._writer.write(json.dumps(message, ensure_ascii=True).encode("ascii") + b"\n")
            await self._writer.drain()
            line = await asyncio.wait_for(self._reader.readline(), 120)
            answer = json.loads(line) if line else None
            if not isinstance(answer, dict) or "error" in answer:
                raise ValueError("refused")
            return answer
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.LimitOverrunError):
            if self._writer is not None:
                self._writer.close()
            self._reader = self._writer = None
            return None


class Prober:
    def __init__(self, env):
        self.door = DoorClient(env.get("SWARM_DOOR", "/door/door.sock"))
        self.port = number(env, "SWARM_PROBE_PORT", 3336, 1024, 65535)
        self.checks = number(env, "SWARM_PROBE_CHECKS", 24, 1, 500)
        self.peers = number(env, "SWARM_PROBE_PEERS", 10, 1, 100)
        self.calls = number(env, "SWARM_PROBE_CALLS", 160, 1, 5000)
        self.routers = routers(env.get("SWARM_PROBE_BOOTSTRAP", ""))
        self.dht = krpc.Dht()
        self.peer_id = b"-SP0100-" + os.urandom(12)
        self.running = set()
        self.finished = []
        self.paused = False
        self.total = 0
        self.void = 0
        self.errors = 0

    async def one(self, job, slots):
        try:
            result = await checkmod.run(self.dht, bytes.fromhex(job["h"]), int(job["size"]), self.peer_id,
                                        slots, peers_wanted=self.peers)
        except Exception as error:  # one check must not end the prober; logged by class
            self.errors += 1
            log("error %s" % type(error).__name__)
            result = {"ok": False, "peers_found": 0, "tried": 0, "connected": 0, "refused": 0, "seeds": 0,
                      "best_have": None, "union_have": None, "pieces": None, "dht_seeds": None,
                      "dht_peers": None, "took_ms": 0}
        result["id"] = job["id"]
        self.total += 1
        self.void += 0 if result["ok"] else 1
        self.finished.append(result)

    async def hand_in(self):
        if self.finished:
            batch, self.finished = self.finished, []
            if await self.door.call({"op": "done", "results": batch}) is None:
                log("the door took no results (%d checks lost)" % len(batch))

    async def main(self):
        await self.dht.start(self.port)
        log("started: %d checks at a time, %d peers a torrent, %d calls in all" % (
            self.checks, self.peers, self.calls))
        slots = asyncio.Semaphore(self.calls)
        last_hello = last_refresh = last_beat = 0.0
        began = time.monotonic()
        while True:
            now = time.monotonic()
            if now - last_beat >= 15:
                last_beat = now
                with open(HEARTBEAT, "w", encoding="ascii") as handle:
                    handle.write("%d\n" % time.time())
            if len(self.dht.table) < 8 or now - last_refresh >= 60:
                last_refresh = now
                if len(self.dht.table) < 8:
                    await self.dht.bootstrap(self.routers)
                else:
                    await self.dht.refresh()
            if now - last_hello >= 30:
                last_hello = now
                answer = await self.door.call({"op": "hello", "stats": {
                    "nodes": len(self.dht.table), "sent": self.dht.sent, "answered": self.dht.answered,
                    "checks": self.total, "void": self.void, "errors": self.errors,
                    "running": len(self.running), "uptime": int(now - began)}})
                self.paused = bool(answer and answer.get("paused"))
            self.running = {task for task in self.running if not task.done()}
            await self.hand_in()
            free = self.checks - len(self.running)
            jobs = []
            if free > 0 and not self.paused and len(self.dht.table) >= 8:
                answer = await self.door.call({"op": "take", "n": free})
                jobs = answer.get("jobs", []) if answer else []
            for job in jobs if isinstance(jobs, list) else ():
                if (isinstance(job, dict) and isinstance(job.get("h"), str) and len(job["h"]) == 40
                        and isinstance(job.get("size"), int) and isinstance(job.get("id"), int)):
                    self.running.add(asyncio.ensure_future(self.one(job, slots)))
            if self.running:
                await asyncio.wait(self.running, timeout=1.0, return_when=asyncio.FIRST_COMPLETED)
            else:
                await asyncio.sleep(2.0 if not jobs else 0.2)


def health(address):
    """0 when the tunnel's probe at `address` answers and the heartbeat is young."""
    import http.client
    try:
        tunnel = http.client.HTTPConnection(address, timeout=4)
        tunnel.request("GET", "/")
        tunnel.getresponse()
        return 0 if time.time() - os.stat(HEARTBEAT).st_mtime < HEARTBEAT_MAX_AGE else 1
    except OSError:
        return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        sys.exit(health(sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1:9999"))
    try:
        asyncio.run(Prober(os.environ).main())
    except KeyboardInterrupt:
        pass
