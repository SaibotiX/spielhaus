# rooms/swarm/app/measure/recorder.py — writes down every few seconds what
# the room and the server take: the measuring phase's notebook.
#
# One sample is one line of JSON in data/swarm/measure/keeper-<day>.jsonl:
# the server and the tunnel's namespace (host.py), bitmagnet's own numbers
# (crawler.py), the index's size and the database's counters
# (index/facts.py), what the prober says about itself, the quality
# control's counters, and the room's own state in words (phase, valve,
# breaker). A part that does not answer is left out of the sample; the
# sample is written all the same.
#
# At every full hour the hour's samples become one line of rollup.jsonl
# (rollup.py); a finished day's file is packed, and the packed days older
# than RAW_DAYS are deleted. The hourly lines are kept: they are small, and
# they are what the findings read. Nothing here holds a torrent's name, a
# hash or an address.

import collections
import gzip
import json
import os
import shutil
import threading
import time

from db import pg
from index import facts
from measure import crawler
from measure import host
from measure import rollup

RAW_DAYS = 21
RING = 1200                        # samples kept in memory for the page (five hours at 15 s)


def day_of(moment):
    return time.strftime("%Y-%m-%d", time.gmtime(moment))


class Recorder:
    def __init__(self, folder, data_dir, pool, door, scheduler, words, seconds=15.0, now=time.time,
                 proc="/proc", cgroup="/sys/fs/cgroup"):
        self.folder = folder
        self.data_dir = data_dir
        self.pool = pool
        self.door = door
        self.scheduler = scheduler
        self.words = words             # a function answering {"phase": ..., "valve": ..., ...}
        self.seconds = seconds
        self.now = now
        self.proc = proc
        self.cgroup = cgroup
        self.latest = None
        self.ring = collections.deque(maxlen=RING)
        self._hour = []
        self._lock = threading.Lock()
        os.makedirs(folder, mode=0o700, exist_ok=True)

    def sample(self):
        """Take one sample, write it, and answer it."""
        now = self.now()
        sample = {"t": round(now, 1)}
        sample.update(host.sample(self.data_dir, self.proc, self.cgroup))
        sample.update(crawler.scrape())
        try:
            with self.pool.conn(wait=5.0) as conn:
                sample.update(facts.read(conn))
        except (pg.PgError, pg.PgGone):
            pass
        if self.door is not None and now - self.door.stats_at < 120:
            sample.update({"probe_" + name: value for name, value in self.door.stats.items()})
        if self.scheduler is not None:
            sample.update({"qc_" + name: value for name, value in self.scheduler.counts.items()})
            sample["qc_flying"] = self.scheduler.flying()
        sample.update(self.words())
        self._write(sample)
        with self._lock:
            previous = self.latest
            self.latest = sample
            self.ring.append(sample)
            if previous is not None and int(previous["t"] // 3600) != int(now // 3600):
                self._close_hour(previous["t"])
            self._hour.append(sample)
        return sample

    def _write(self, sample):
        path = os.path.join(self.folder, "keeper-%s.jsonl" % day_of(sample["t"]))
        descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "a", encoding="ascii") as handle:
            handle.write(json.dumps(sample, ensure_ascii=True, separators=(",", ":")) + "\n")

    def _close_hour(self, moment):
        line = rollup.roll(self._hour)
        self._hour = []
        if line is not None:
            line["t"] = int(moment // 3600) * 3600
            path = os.path.join(self.folder, "rollup.jsonl")
            descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "a", encoding="ascii") as handle:
                handle.write(json.dumps(line, ensure_ascii=True, separators=(",", ":")) + "\n")
        if day_of(moment) != day_of(self.now()):
            threading.Thread(target=self.tidy, name="swarm-tidy", daemon=True).start()

    def tidy(self):
        """Pack the finished days, delete the packed days older than RAW_DAYS."""
        today, limit = day_of(self.now()), day_of(self.now() - RAW_DAYS * 86400)
        for name in sorted(os.listdir(self.folder)):
            path = os.path.join(self.folder, name)
            if name.startswith("keeper-") and name.endswith(".jsonl") and name[7:17] < today:
                with open(path, "rb") as source, gzip.open(path + ".gz", "wb", compresslevel=6) as packed:
                    shutil.copyfileobj(source, packed)
                os.unlink(path)
            elif name.startswith("keeper-") and name.endswith(".jsonl.gz") and name[7:17] < limit:
                os.unlink(path)

    def recent(self, seconds):
        """The samples of the last `seconds`, oldest first (from memory)."""
        limit = self.now() - seconds
        with self._lock:
            return [sample for sample in self.ring if sample["t"] >= limit]

    def current_hour(self):
        """The running hour as a rollup line (it is not in the file yet)."""
        with self._lock:
            return rollup.roll(list(self._hour))

    def rollups(self, since=0):
        """The hourly lines from `since` on, oldest first, the running hour last."""
        found = []
        try:
            with open(os.path.join(self.folder, "rollup.jsonl"), encoding="ascii", errors="replace") as handle:
                for text in handle:
                    try:
                        line = json.loads(text)
                    except ValueError:
                        continue
                    if isinstance(line, dict) and isinstance(line.get("t"), (int, float)) and line["t"] >= since:
                        found.append(line)
        except OSError:
            pass
        running = self.current_hour()
        if running is not None and running["t"] >= since:
            found.append(running)
        return found

    def run_forever(self, sleep, log):
        while True:
            began = time.monotonic()
            try:
                self.sample()
            except Exception as error:  # the notebook must go on; logged by class
                log("recorder error %s" % type(error).__name__)
            sleep(max(1.0, self.seconds - (time.monotonic() - began)))
