# rooms/swarm/app/measure/host.py — reads what the kernel says about the
# server, the tunnel's namespace and this container, as plain numbers.
#
# A container sees the whole server in /proc: its memory, its swap, how
# long its tasks stood still waiting for memory, processor or disk
# (/proc/pressure, the kernel's own measure of "it is too much"), its
# processor time and its counter of processes ended for want of memory.
# The network files are those of the namespace the container lives in,
# here the house's second tunnel: what goes through tun0 is everything that
# namespace sends and receives through the VPN, and the connection table
# is that namespace's own.
#
# Every reader answers {} or None when its file is not there (another
# kernel, a local machine): a missing number is left out, never guessed.
# Counters are handed on as the kernel counts them (since boot); rollup.py
# makes rates of them.

import os


def _read(path, limit=65536):
    try:
        with open(path, "rb") as handle:
            return handle.read(limit).decode("ascii", "replace")
    except OSError:
        return ""


def _pairs(text):
    """{first word: second word as a number} of lines like "name 123"."""
    found = {}
    for line in text.splitlines():
        parts = line.replace(":", " ").split()
        if len(parts) >= 2 and parts[1].lstrip("-").isdigit():
            found[parts[0]] = int(parts[1])
    return found


def meminfo(proc="/proc"):
    told = _pairs(_read(os.path.join(proc, "meminfo")))
    names = {"MemTotal": "mem_total", "MemAvailable": "mem_avail", "SwapTotal": "swap_total",
             "SwapFree": "swap_free"}
    return {short: told[name] * 1024 for name, short in names.items() if name in told}


def pressure(proc="/proc"):
    """The share of the last 10 and 60 seconds in which tasks stood still
    (some: at least one; full: all of them), and the total in microseconds."""
    found = {}
    for kind in ("memory", "cpu", "io"):
        short = {"memory": "mem", "cpu": "cpu", "io": "io"}[kind]
        for line in _read(os.path.join(proc, "pressure", kind)).splitlines():
            parts = line.split()
            if not parts or parts[0] not in ("some", "full"):
                continue
            for item in parts[1:]:
                name, _, value = item.partition("=")
                try:
                    if name in ("avg10", "avg60"):
                        found["psi_%s_%s%s" % (short, parts[0], name[3:])] = float(value)
                    elif name == "total":
                        found["psi_%s_%s_us" % (short, parts[0])] = int(value)
                except ValueError:
                    continue
    return found


def vmstat(proc="/proc"):
    told = _pairs(_read(os.path.join(proc, "vmstat"), 262144))
    return {name: told[name] for name in ("pswpin", "pswpout", "pgmajfault", "oom_kill") if name in told}


def cpu(proc="/proc"):
    """Processor time since boot in ticks: all of it, the busy part, the
    part spent waiting for the disk; and the number of processors."""
    lines = _read(os.path.join(proc, "stat")).splitlines()
    if not lines or not lines[0].startswith("cpu "):
        return {}
    numbers = [int(part) for part in lines[0].split()[1:9] if part.isdigit()]
    if len(numbers) < 8:
        return {}
    idle, iowait = numbers[3], numbers[4]
    return {"cpu_total_j": sum(numbers), "cpu_busy_j": sum(numbers) - idle - iowait, "cpu_iowait_j": iowait,
            "cpu_steal_j": numbers[7],
            "cpus": sum(1 for line in lines if line.startswith("cpu") and line[3:4].isdigit())}


def uptime(proc="/proc"):
    """How long the server has been up, in seconds: what turns a counter since boot into a rate."""
    parts = _read(os.path.join(proc, "uptime")).split()
    try:
        return {"uptime": float(parts[0])}
    except (IndexError, ValueError):
        return {}


def loadavg(proc="/proc"):
    parts = _read(os.path.join(proc, "loadavg")).split()
    try:
        return {"load1": float(parts[0])}
    except (IndexError, ValueError):
        return {}


def netdev(proc="/proc"):
    """Bytes and packets through the namespace's tunnel devices since they came up."""
    total = [0, 0, 0, 0]
    seen = False
    for line in _read(os.path.join(proc, "net", "dev")).splitlines():
        name, _, rest = line.partition(":")
        parts = rest.split()
        if name.strip().startswith(("tun", "wg")) and len(parts) >= 10 and all(p.isdigit() for p in parts[:10]):
            seen = True
            total = [total[0] + int(parts[0]), total[1] + int(parts[1]),
                     total[2] + int(parts[8]), total[3] + int(parts[9])]
    return dict(zip(("tun_rx", "tun_rxp", "tun_tx", "tun_txp"), total)) if seen else {}


def conntrack(proc="/proc"):
    """How many connections the namespace's firewall is keeping track of, and its limit."""
    found = {}
    for name, short in (("nf_conntrack_count", "ct"), ("nf_conntrack_max", "ct_max")):
        text = _read(os.path.join(proc, "sys", "net", "netfilter", name)).strip()
        if text.isdigit():
            found[short] = int(text)
    return found


def sockstat(proc="/proc"):
    found = {}
    for line in _read(os.path.join(proc, "net", "sockstat")).splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] in ("TCP:", "UDP:") and parts[1] == "inuse" and parts[2].isdigit():
            found[parts[0][:3].lower()] = int(parts[2])
    return found


def own_cgroup(root="/sys/fs/cgroup"):
    """What this container itself takes."""
    found = {}
    for name, short in (("memory.current", "self_mem"), ("memory.peak", "self_peak"),
                        ("pids.current", "self_pids")):
        text = _read(os.path.join(root, name)).strip()
        if text.isdigit():
            found[short] = int(text)
    usage = _pairs(_read(os.path.join(root, "cpu.stat"))).get("usage_usec")
    if usage is not None:
        found["self_cpu_us"] = usage
    return found


def disk(path):
    try:
        told = os.statvfs(path)
    except OSError:
        return {}
    return {"disk_free": told.f_bavail * told.f_frsize, "disk_total": told.f_blocks * told.f_frsize}


def sample(data_dir, proc="/proc", cgroup="/sys/fs/cgroup"):
    """Everything above as one flat dictionary."""
    found = {}
    for part in (meminfo(proc), pressure(proc), vmstat(proc), cpu(proc), uptime(proc), loadavg(proc), netdev(proc),
                 conntrack(proc), sockstat(proc), own_cgroup(cgroup), disk(data_dir)):
        found.update(part)
    return found
