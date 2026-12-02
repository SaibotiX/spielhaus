# rooms/swarm/app/measure/hostfiles.py — reads what the house's own sampler
# wrote about every container: the numbers the room cannot see from inside.
#
# A container sees the server as a whole and itself, but not the other
# containers. The host can: every two minutes the house's heal timer runs
# rooms/swarm/tick.sh, which writes one line into data/swarm.host/
# host-<day>.jsonl with, for every container of the house, its memory (now,
# its highest ever, the part in swap), its processor time, what it read
# from and wrote to the disk, its number of processes, how often the kernel
# ended one of its processes for want of memory, and how long its tasks
# stood still waiting for memory, processor and disk. The room mounts that
# folder read-only.
#
# A line is {"t": time, "c": {container: {number name: number}}}; anything
# else in a line is dropped, and so is a line longer than MAX_LINE.

import gzip
import json
import os
import re
import time

MAX_LINE = 512 * 1024
NAME = re.compile(r"host-(\d{4}-\d{2}-\d{2})\.jsonl(\.gz)?")
CONTAINER = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
COUNTERS = frozenset(("cpu", "io_r", "io_w", "oom", "psi_mem", "psi_mem_full", "psi_cpu", "psi_io", "psi_io_full"))


def clean(line):
    """One line with only what a line may hold, or None."""
    if not isinstance(line, dict) or not isinstance(line.get("t"), (int, float)) or isinstance(line["t"], bool):
        return None
    containers = {}
    for name, numbers in (line.get("c") or {}).items() if isinstance(line.get("c"), dict) else ():
        if not (isinstance(name, str) and CONTAINER.fullmatch(name) and isinstance(numbers, dict)):
            continue
        containers[name] = {key: value for key, value in numbers.items()
                            if isinstance(key, str) and key.isidentifier() and len(key) <= 16
                            and isinstance(value, (int, float)) and not isinstance(value, bool)}
    return {"t": line["t"], "c": containers}


def before(folder):
    """The sampler's very first line (before.json), cleaned, or None."""
    try:
        with open(os.path.join(folder, "before.json"), encoding="ascii", errors="replace") as handle:
            return clean(json.loads(handle.read(MAX_LINE)))
    except (OSError, ValueError):
        return None


def read(folder, since=0, now=time.time):
    """Every line from `since` on, oldest first."""
    found = []
    first_day = time.strftime("%Y-%m-%d", time.gmtime(since)) if since else ""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        match = NAME.fullmatch(name)
        if not match or match.group(1) < first_day:
            continue
        opener = gzip.open if match.group(2) else open
        try:
            with opener(os.path.join(folder, name), "rt", encoding="ascii", errors="replace") as handle:
                for text in handle:
                    if len(text) > MAX_LINE:
                        continue
                    try:
                        line = clean(json.loads(text))
                    except ValueError:
                        continue
                    if line is not None and line["t"] >= since:
                        found.append(line)
        except (OSError, EOFError):
            continue
    return found
