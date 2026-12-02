#!/usr/bin/env python3
# rooms/swarm/tools/hostsample.py — the house's sampler: one line about every
# container of the house, written on the host (rooms/swarm/tick.sh runs it
# every two minutes).
#
#   python3 -I -S -B rooms/swarm/tools/hostsample.py <folder> [<events file>]
#
# For every running container named spielhaus-<name> it reads the kernel's
# own account of it (the control group's files under /sys/fs/cgroup) and
# appends {"t": time, "c": {<name>: {...}}} to <folder>/host-<day>.jsonl:
#   mem, peak, swap      memory now, the highest since the container
#                        started, the part in swap (bytes)
#   anon, file           what of `mem` is the programs' own and what is
#                        cached files (the kernel gives the latter back)
#   cpu                  processor time used so far (microseconds)
#   io_r, io_w           bytes read from and written to disks so far
#   pids                 processes and threads now
#   oom                  how often the kernel ended one of its processes for
#                        want of memory
#   psi_mem, psi_mem_full, psi_cpu, psi_io, psi_io_full
#                        how long its tasks stood still waiting for memory,
#                        a processor, the disk (microseconds so far; "full":
#                        all of them at once)
#   lim, pids_lim        its own limits, when it has any
#   age                  seconds since the container started
# Finished days are packed; packed days older than KEEP_DAYS are deleted.
# The very first line is also kept as <folder>/before.json and never
# written again: the counters above count since each container started, so
# that first line, with every container's age, says what the other rooms
# took and how long they stood still BEFORE the Swarm room ran. The
# findings compare with it.
#
# With an events file (the room's own list, data/swarm/events.jsonl) it also
# prints, for every event since the last run that the operator should hear of,
# one line `NOTIFY<TAB>title<TAB>sentence`. That file is written by a
# container, so it is read as data: its last bytes only, without following a
# link, and of an event only its kind (out of a fixed list) and its numbers
# go into the sentence.
#
# It prints nothing else and names no container but by its room's name.
# Standard library only; never mounted into a container.

import calendar
import gzip
import json
import os
import shutil
import subprocess
import sys
import time

# where Docker keeps a container's control group: in the house's own slice (the server puts every container of
# a project into the project's slice), in the host's system slice, and on a host whose init system makes no slices
CGROUPS = ("/sys/fs/cgroup/spielhaus.slice/docker-%s.scope", "/sys/fs/cgroup/system.slice/docker-%s.scope",
           "/sys/fs/cgroup/docker/%s")
KEEP_DAYS = 60
EVENT_BYTES = 64 * 1024
GIB = 1024.0 ** 3
SENTENCES = {
    "breaker_open": ("swarm: breaker open", "the Swarm room's crawl is held: the server was in trouble ({reason}); "
                     "free memory and swap {headroom_pct} %, stood still for memory {pressure} % of a minute, "
                     "data disk {disk_gb} GB free; opening number {trips} today"),
    "breaker_latch": ("swarm: breaker latched", "the breaker opened {trips} times within a day: the crawl stays held "
                      "until you release it on the room's page. The room does not fit the server as it is"),
    "breaker_close": ("swarm: breaker closed", "the server is well again after {seconds} s; the crawl goes on"),
    "archive_written": ("swarm: generation archived", "generation {generation} ended: {torrents} torrents, database "
                        "{db_gb} GB, kept as an archive of {archive_gb} GB"),
    "archive_failed": ("swarm: archive failed", "the archive of generation {generation} could not be written "
                       "(try {tries}); after two tries the generation is deleted without one"),
    "generation_deleted": ("swarm: generation deleted", "generation {generation} ({db_gb} GB) was deleted without an "
                           "archive ({why})"),
    "generation_started": ("swarm: new generation", "generation {generation} of the index began, empty"),
    "schema_differs": ("swarm: bitmagnet differs", "this bitmagnet names {columns} column(s) differently than the "
                       "room reads them: no check is written until the room's code follows"),
}


def read(path, limit=65536):
    try:
        with open(path, "rb") as handle:
            return handle.read(limit).decode("ascii", "replace")
    except OSError:
        return ""


def pairs(text):
    found = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            found[parts[0]] = int(parts[1])
    return found


def stalled(text, kind):
    """The total of one line ("some" or "full") of a pressure file, in microseconds."""
    for line in text.splitlines():
        if line.startswith(kind + " "):
            for item in line.split():
                if item.startswith("total=") and item[6:].isdigit():
                    return int(item[6:])
    return None


def container(base):
    """One container's numbers."""
    found = {}
    for name, short in (("memory.current", "mem"), ("memory.peak", "peak"), ("memory.swap.current", "swap"),
                        ("pids.current", "pids"), ("memory.max", "lim"), ("pids.max", "pids_lim")):
        text = read(os.path.join(base, name)).strip()
        if text.isdigit():
            found[short] = int(text)
    stat = pairs(read(os.path.join(base, "memory.stat")))
    for name in ("anon", "file"):
        if name in stat:
            found[name] = stat[name]
    usage = pairs(read(os.path.join(base, "cpu.stat"))).get("usage_usec")
    if usage is not None:
        found["cpu"] = usage
    read_bytes = written = 0
    for line in read(os.path.join(base, "io.stat")).splitlines():
        for item in line.split()[1:]:
            name, _, value = item.partition("=")
            if value.isdigit():
                read_bytes += int(value) if name == "rbytes" else 0
                written += int(value) if name == "wbytes" else 0
    found["io_r"], found["io_w"] = read_bytes, written
    oom = pairs(read(os.path.join(base, "memory.events"))).get("oom_kill")
    if oom is not None:
        found["oom"] = oom
    for name, short in (("memory.pressure", "psi_mem"), ("cpu.pressure", "psi_cpu"), ("io.pressure", "psi_io")):
        text = read(os.path.join(base, name))
        some, full = stalled(text, "some"), stalled(text, "full")
        if some is not None:
            found[short] = some
        if full is not None and short != "psi_cpu":
            found[short + "_full"] = full
    return found


def started(text):
    """A container's start as Docker writes it (2030-05-20T08:12:33.123456789Z) as a Unix time, or None."""
    try:
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def ages(idents, now):
    """{container id: seconds since it started}."""
    if not idents:
        return {}
    try:
        told = subprocess.run(["docker", "inspect", "--format", "{{.Id}} {{.State.StartedAt}}", *idents],
                              capture_output=True, timeout=20).stdout.decode("ascii", "replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for line in told.splitlines():
        ident, _, when = line.partition(" ")
        begun = started(when)
        if begun is not None and 0 <= now - begun < 10 * 365 * 86400:
            found[ident] = int(now - begun)
    return found


def sample():
    try:
        listed = subprocess.run(["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"],
                                capture_output=True, timeout=20, check=True).stdout.decode("ascii", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    found = {}
    wanted = [line.partition(" ") for line in listed.splitlines()]
    wanted = [(ident, name) for ident, _, name in wanted if name.startswith("spielhaus-") and len(ident) == 64
              and all(c in "0123456789abcdef" for c in ident)]
    old = ages([ident for ident, _name in wanted], time.time())
    for ident, name in wanted:
        numbers = next((found_ for found_ in (container(base % ident) for base in CGROUPS) if "mem" in found_), {})
        if "mem" in numbers:
            if ident in old:
                numbers["age"] = old[ident]
            found[name[len("spielhaus-"):]] = numbers
    return {"t": int(time.time()), "c": found}


def keep_before(folder, line):
    """Keep the very first line as before.json; never written a second time."""
    path = os.path.join(folder, "before.json")
    if os.path.lexists(path):
        return
    part = path + ".new"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644), "w",
              encoding="ascii") as handle:
        json.dump(line, handle, ensure_ascii=True, separators=(",", ":"))
    os.replace(part, path)


def append(folder, line):
    day = time.strftime("%Y-%m-%d", time.gmtime(line["t"]))
    path = os.path.join(folder, "host-%s.jsonl" % day)
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    with os.fdopen(descriptor, "a", encoding="ascii") as handle:
        handle.write(json.dumps(line, ensure_ascii=True, separators=(",", ":")) + "\n")
    limit = time.strftime("%Y-%m-%d", time.gmtime(line["t"] - KEEP_DAYS * 86400))
    for name in sorted(os.listdir(folder)):
        full = os.path.join(folder, name)
        if not name.startswith("host-") or os.path.islink(full):
            continue
        if name.endswith(".jsonl") and name[5:15] < day:
            with open(full, "rb") as source, gzip.open(full + ".gz", "wb") as packed:
                shutil.copyfileobj(source, packed)
            os.unlink(full)
        elif name.endswith(".jsonl.gz") and name[5:15] < limit:
            os.unlink(full)


def number(event, name, scale=1.0, digits=0):
    value = event.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "?"
    return ("%%.%df" % digits) % (value * scale)


def word(event, name):
    value = event.get(name)
    return value if isinstance(value, str) and value.replace("_", "").isalnum() and len(value) <= 24 else "?"


def notices(events_file, marker):
    """[(title, sentence)] for the events newer than the marker; moves the marker."""
    try:
        with open(marker, encoding="ascii") as handle:
            last = int(handle.read(32).strip() or 0)
    except (OSError, ValueError):
        last = None
    try:
        descriptor = os.open(events_file, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return []
    with os.fdopen(descriptor, "rb") as handle:
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - EVENT_BYTES))
        lines = handle.read().decode("ascii", "replace").splitlines()
    found, newest = [], last or 0
    for text in lines:
        try:
            event = json.loads(text)
        except ValueError:
            continue
        if not isinstance(event, dict) or not isinstance(event.get("t"), int) or isinstance(event["t"], bool):
            continue
        newest = max(newest, event["t"])
        if last is None or event["t"] <= last or event.get("kind") not in SENTENCES:
            continue                                   # the very first run tells nothing of the past
        title, sentence = SENTENCES[event["kind"]]
        found.append((title, sentence.format(
            reason=word(event, "reason"), why=word(event, "why"), trips=number(event, "trips"),
            headroom_pct=number(event, "headroom", 100), pressure=number(event, "pressure", 1, 1),
            disk_gb=number(event, "disk_free", 1 / GIB), seconds=number(event, "seconds"),
            generation=number(event, "generation"), torrents=number(event, "torrents"),
            db_gb=number(event, "db_bytes", 1 / GIB, 1), archive_gb=number(event, "bytes", 1 / GIB, 2),
            tries=number(event, "tries"), columns=number(event, "columns"))))
    part = marker + ".new"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644), "w",
              encoding="ascii") as handle:
        handle.write("%d\n" % newest)
    os.replace(part, marker)
    return found[-5:]


def main(argv):
    if not 1 <= len(argv) <= 2 or not os.path.isdir(argv[0]) or os.path.islink(argv[0]):
        return 2
    line = sample()
    if line is not None:
        keep_before(argv[0], line)
        append(argv[0], line)
    if len(argv) == 2:
        for title, sentence in notices(argv[1], os.path.join(argv[0], "notified")):
            print("NOTIFY\t%s\t%s" % (title, sentence))
    return 0 if line is not None else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
