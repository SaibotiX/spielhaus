# rooms/swarm/app/measure/findings.py — reads the notebook and says what it
# means: does the room fit the server, what does each part of it take, who
# else in the house pays for it, how fast does the index fill, and what
# limits should the room get when the measuring phase ends.
#
# Three kinds of hours are told apart by what the keeper wrote into every
# sample: `baseline` (the house without the crawl, measured first), `crawl`
# (the valve said run) and `held` (the operator or the breaker held it). The
# findings compare the crawl's hours with the baseline's.
#
# A room that began to crawl at once has no baseline hours. It still has a
# "before": at its very first start the room and the host's sampler each
# kept one picture (before.json). The kernel counts since the server's last
# boot how long everything stood still and how busy the processors were,
# and since each container's start what that container took; divided by
# the time each has been up, those are averages of the time before the
# room. Memory cannot be had backwards: its "before" is the one moment of
# the first start. `before` in the answer says which kind of "before" the
# numbers are.
#
# Where the numbers come from:
#   the hourly lines of the recorder    the server as a whole, the tunnel's
#                                       namespace, bitmagnet, the database
#   the host's two-minute lines         every container of the house: the
#                                       room's own four, the tunnel's, and
#                                       all the others (hostfiles.py)
#   the events                          how often the breaker opened
#   the history                         how large generations and their
#                                       archives were
# What comes out is a dictionary of plain numbers plus `advice`: sentences
# with a level (ok, note, warn) that say what to do. The marks used for
# those sentences are the constants below; they are judgments, written
# down in one place so they can be argued with. No number here is a limit
# that is enforced: enforcing is the breaker's and the cap's.

import math

MIB = 1024 ** 2
GIB = 1024 ** 3
ROOM = ("swarm", "swarm-db", "swarm-crawl", "swarm-probe")
TUNNEL = "browser-tunnel"
EARLY_HOURS = 6                    # fewer crawl hours than this: nothing is concluded
STALL_STRAINED = 1.0               # percent of the time the whole server stood still for memory
HEADROOM_STRAINED = 0.20
CPU_FULL = 85.0                    # percent of all processors busy, as an hour's mean
TABLE_FULL = 0.8                   # share of the tunnel's connection table
NEAR_LIMIT = 0.8                   # a container this close to its own limit
MARGIN = 1.3                       # a suggested limit: this much above the highest value seen
STALL_MORE = 10.0                  # seconds an hour more than in the baseline: "pays for it"
KEEP_SHARE = 0.9                   # a verdict is rechecked before fewer than this still hold
GAP_SECONDS = 600                  # two host lines further apart are not compared
BEFORE_MIN_SECONDS = 3600          # a server or container up for less than this says nothing about "before"


def classes(rollups):
    """{hour: "baseline" | "crawl" | "held"} and the hours' lines by class."""
    by_hour, sets = {}, {"baseline": [], "crawl": [], "held": []}
    for line in rollups:
        words = line.get("w", {})
        kind = "crawl" if words.get("valve") == "run" else ("baseline" if words.get("phase") == "baseline"
                                                            else "held")
        by_hour[int(line["t"] // 3600)] = kind
        sets[kind].append(line)
    return by_hour, sets


def level(lines, key):
    """{"min", "mean", "max"} of a level over hourly lines, or None."""
    values = [(line["g"][key], line.get("n", 1)) for line in lines if key in line.get("g", {})]
    if not values:
        return None
    weight = sum(count for _value, count in values)
    return {"min": min(value[0] for value, _count in values),
            "mean": sum(value[1] * count for value, count in values) / weight,
            "max": max(value[2] for value, _count in values)}


def grown(lines, key):
    values = [line["c"][key] for line in lines if key in line.get("c", {})]
    return sum(values) if values else None


def seconds_of(lines, step):
    return sum(line.get("n", 0) for line in lines) * step


def rate(lines, key, step):
    """A counter's growth per second over the lines, or None."""
    total, time = grown(lines, key), seconds_of(lines, step)
    return total / time if total is not None and time > 0 else None


def _round(value, digits=2):
    return None if value is None else round(value, digits)


def house(lines, step):
    """The server as a whole over a set of hours."""
    time = seconds_of(lines, step)
    if time <= 0:
        return None

    def stalled(key):
        total = grown(lines, key)
        return None if total is None else round(100.0 * total / (time * 1e6), 3)

    avail, swap_free = level(lines, "mem_avail"), level(lines, "swap_free")
    total, swap_total = level(lines, "mem_total"), level(lines, "swap_total")
    busy, ticks = grown(lines, "cpu_busy_j"), grown(lines, "cpu_total_j")
    iowait = grown(lines, "cpu_iowait_j")
    found = {
        "hours": round(time / 3600.0, 1),
        "mem_avail_mean": avail and int(avail["mean"]), "mem_avail_min": avail and int(avail["min"]),
        "swap_used_mean": swap_free and swap_total and int(swap_total["mean"] - swap_free["mean"]),
        "swap_used_max": swap_free and swap_total and int(swap_total["max"] - swap_free["min"]),
        "stall_mem_full": stalled("psi_mem_full_us"), "stall_mem_some": stalled("psi_mem_some_us"),
        "stall_cpu_some": stalled("psi_cpu_some_us"), "stall_io_some": stalled("psi_io_some_us"),
        "stall_io_full": stalled("psi_io_full_us"),
        "cpu_busy": round(100.0 * busy / ticks, 1) if busy is not None and ticks else None,
        "cpu_iowait": round(100.0 * iowait / ticks, 1) if iowait is not None and ticks else None,
        "swap_pages_s": _round((rate(lines, "pswpin", step) or 0) + (rate(lines, "pswpout", step) or 0), 1),
        "major_faults_s": _round(rate(lines, "pgmajfault", step), 1),
        "load1_mean": _round((level(lines, "load1") or {}).get("mean")),
        "load1_max": _round((level(lines, "load1") or {}).get("max")),
        "oom_kills": grown(lines, "oom_kill"),
    }
    if avail and total:
        whole = total["mean"] + (swap_total["mean"] if swap_total else 0)
        found["headroom_min"] = round((avail["min"] + (swap_free["min"] if swap_free else 0)) / whole, 3)
    return found


def house_before(sample):
    """The server before the room, from the one sample of its first start: rates
    as averages since the server's last boot, memory as it was at that moment."""
    time = sample.get("uptime") or 0
    if time < BEFORE_MIN_SECONDS:
        return None

    def stalled(key):
        return round(100.0 * sample[key] / (time * 1e6), 3) if key in sample else None

    busy, ticks, iowait = sample.get("cpu_busy_j"), sample.get("cpu_total_j"), sample.get("cpu_iowait_j")
    used = sample["swap_total"] - sample["swap_free"] if "swap_total" in sample and "swap_free" in sample else None
    found = {
        "hours": round(time / 3600.0, 1), "since_boot": True,
        "mem_avail_mean": sample.get("mem_avail"), "mem_avail_min": sample.get("mem_avail"),
        "swap_used_mean": used, "swap_used_max": used,
        "stall_mem_full": stalled("psi_mem_full_us"), "stall_mem_some": stalled("psi_mem_some_us"),
        "stall_cpu_some": stalled("psi_cpu_some_us"), "stall_io_some": stalled("psi_io_some_us"),
        "stall_io_full": stalled("psi_io_full_us"),
        "cpu_busy": round(100.0 * busy / ticks, 1) if busy is not None and ticks else None,
        "cpu_iowait": round(100.0 * iowait / ticks, 1) if iowait is not None and ticks else None,
        "swap_pages_s": round((sample.get("pswpin", 0) + sample.get("pswpout", 0)) / time, 1),
        "major_faults_s": round(sample["pgmajfault"] / time, 1) if "pgmajfault" in sample else None,
        "load1_mean": sample.get("load1"), "load1_max": None, "oom_kills": sample.get("oom_kill"),
    }
    if "mem_avail" in sample and "mem_total" in sample:
        found["headroom_min"] = round((sample["mem_avail"] + sample.get("swap_free", 0))
                                      / (sample["mem_total"] + sample.get("swap_total", 0)), 3)
    return found


def container_before(numbers):
    """One container before the room, from the sampler's first line: what it
    took on average since it started; None for one that started too lately."""
    age = numbers.get("age") or 0
    if age < BEFORE_MIN_SECONDS:
        return None

    def an_hour(key):
        return round(numbers[key] / 1e6 * 3600 / age, 2) if key in numbers else None

    return {
        "since_start": True, "mem_mean": numbers.get("mem", 0), "mem_max": numbers.get("mem", 0),
        "own_max": numbers.get("anon", 0), "peak": numbers.get("peak", 0), "swap_max": numbers.get("swap", 0),
        "pids_max": numbers.get("pids", 0), "lim": numbers.get("lim"), "pids_lim": numbers.get("pids_lim"),
        "oom": numbers.get("oom", 0),
        "cores": round(numbers["cpu"] / 1e6 / age, 3) if "cpu" in numbers else None, "cores_max": None,
        "read_mb_day": round(numbers["io_r"] / MIB * 86400 / age, 1) if "io_r" in numbers else None,
        "written_mb_day": round(numbers["io_w"] / MIB * 86400 / age, 1) if "io_w" in numbers else None,
        "stall_mem_s_hour": an_hour("psi_mem"), "stall_cpu_s_hour": an_hour("psi_cpu"),
        "stall_io_s_hour": an_hour("psi_io"),
    }


def tunnel(lines, step):
    """What went through the VPN from the tunnel's namespace."""
    time = seconds_of(lines, step)
    if time <= 0:
        return None
    down, up = rate(lines, "tun_rx", step), rate(lines, "tun_tx", step)
    hours = [(line["c"].get("tun_rx", 0) + line["c"].get("tun_tx", 0)) * 8 / 1e6 / (line["n"] * step)
             for line in lines if line.get("n")]
    table, limit = level(lines, "ct"), level(lines, "ct_max")
    return {
        "mbit_down": _round(down and down * 8 / 1e6), "mbit_up": _round(up and up * 8 / 1e6),
        "mbit_busiest_hour": _round(max(hours)) if hours else None,
        "gb_day": _round(((down or 0) + (up or 0)) * 86400 / GIB),
        "packets_s": _round((rate(lines, "tun_rxp", step) or 0) + (rate(lines, "tun_txp", step) or 0), 0),
        "table_max": table and int(table["max"]), "table_limit": limit and int(limit["max"]),
        "tcp_max": (level(lines, "tcp") or {}).get("max"), "udp_max": (level(lines, "udp") or {}).get("max"),
    }


def crawler(lines, step):
    """bitmagnet by its own numbers."""
    if not any("bm_rss" in line.get("g", {}) for line in lines):
        return None
    asked, failed = grown(lines, "bm_dht_ok"), grown(lines, "bm_dht_err")
    fetched, lost = grown(lines, "bm_meta_ok"), grown(lines, "bm_meta_err")
    rss = level(lines, "bm_rss")
    return {
        "rss_mean": rss and int(rss["mean"]), "rss_max": rss and int(rss["max"]),
        "cores": _round(rate(lines, "bm_cpu_s", step)),
        "torrents_hour": _round((rate(lines, "bm_torrents", step) or 0) * 3600, 0),
        "rescrapes_hour": _round((rate(lines, "bm_sources", step) or 0) * 3600, 0),
        "dht_questions_s": _round(((asked or 0) + (failed or 0)) / max(1, seconds_of(lines, step)), 0),
        "dht_unanswered": _round(failed / (asked + failed), 3) if asked is not None and failed is not None
        and asked + failed else None,
        "descriptions_lost": _round(lost / (fetched + lost), 3) if fetched is not None and lost is not None
        and fetched + lost else None,
        "queue_max": (level(lines, "bm_q_pending") or {}).get("max"),
        "goroutines_max": (level(lines, "bm_goroutines") or {}).get("max"),
    }


def index(lines, step, cap_bytes, history):
    """How the index fills."""
    sized = [line for line in lines if "db_bytes" in line.get("g", {})]
    if not sized:
        return None
    last = sized[-1]["g"]
    size = int(last["db_bytes"][2] + last.get("wal_bytes", [0, 0, 0])[2])
    torrents = int(last.get("n_torrents", [0, 0, 0])[2])
    found = {"bytes": size, "db_bytes": int(last["db_bytes"][2]), "torrents": torrents,
             "bytes_per_torrent": int(last["db_bytes"][2] / torrents) if torrents > 1000 else None,
             "cap_share": round(size / cap_bytes, 3) if cap_bytes else None,
             "tables": {name[3:]: int(value[2]) for name, value in last.items() if name.startswith("sz_")},
             "written_s": _round(rate(sized, "db_tup_ins", step), 1),
             "read_from_disk_s": _round(rate(sized, "db_blks_read", step), 1)}
    start = max((entry.get("ended", 0) for entry in history), default=0)
    run = [line for line in sized if line["t"] >= start]
    if len(run) >= 3 and run[-1]["t"] > run[0]["t"]:
        days = (run[-1]["t"] - run[0]["t"]) / 86400.0
        growth = (run[-1]["g"]["db_bytes"][1] - run[0]["g"]["db_bytes"][1]) / days
        found["bytes_day"] = int(growth)
        if growth > 0 and cap_bytes:
            found["days_to_cap"] = round(max(0.0, cap_bytes - size) / growth, 1)
            found["days_per_generation"] = round(cap_bytes / growth, 1)
    archived = [entry for entry in history if entry.get("outcome") == "archived" and entry.get("db_bytes")]
    if archived:
        found["archive_share"] = round(sum(entry["archive_bytes"] for entry in archived)
                                       / sum(entry["db_bytes"] for entry in archived), 4)
    found["generations"] = {"archived": len(archived),
                            "deleted": sum(1 for entry in history if entry.get("outcome") == "deleted")}
    return found


def containers(host_lines, by_hour):
    """{container: {class: numbers}} from the host's lines."""
    found, before = {}, {}
    for line in host_lines:
        kind = by_hour.get(int(line["t"] // 3600))
        if kind is None:
            continue
        for name, now in line["c"].items():
            entry = found.setdefault(name, {}).setdefault(kind, {
                "n": 0, "mem_sum": 0, "mem_max": 0, "own_max": 0, "peak": 0, "swap_max": 0, "pids_max": 0,
                "seconds": 0.0,
                "cpu_us": 0, "cores_max": 0.0, "io_r": 0, "io_w": 0, "stall_mem_us": 0, "stall_cpu_us": 0,
                "stall_io_us": 0, "oom": 0, "lim": None, "pids_lim": None})
            entry["n"] += 1
            entry["mem_sum"] += now.get("mem", 0)
            entry["mem_max"] = max(entry["mem_max"], now.get("mem", 0))
            entry["own_max"] = max(entry["own_max"], now.get("anon", 0))
            entry["peak"] = max(entry["peak"], now.get("peak", 0))
            entry["swap_max"] = max(entry["swap_max"], now.get("swap", 0))
            entry["pids_max"] = max(entry["pids_max"], now.get("pids", 0))
            entry["lim"], entry["pids_lim"] = now.get("lim"), now.get("pids_lim")
            last = before.get(name)
            before[name] = (line["t"], kind, now)
            if last is None or last[1] != kind or not 0 < line["t"] - last[0] <= GAP_SECONDS:
                continue
            gap, old = line["t"] - last[0], last[2]
            if any(now.get(key, 0) < old.get(key, 0) for key in ("cpu", "io_w", "psi_mem")):
                continue                                # the container started again: its counters began anew
            entry["seconds"] += gap
            used = now.get("cpu", 0) - old.get("cpu", 0)
            entry["cpu_us"] += used
            entry["cores_max"] = max(entry["cores_max"], used / 1e6 / gap)
            entry["io_r"] += now.get("io_r", 0) - old.get("io_r", 0)
            entry["io_w"] += now.get("io_w", 0) - old.get("io_w", 0)
            entry["stall_mem_us"] += now.get("psi_mem", 0) - old.get("psi_mem", 0)
            entry["stall_cpu_us"] += now.get("psi_cpu", 0) - old.get("psi_cpu", 0)
            entry["stall_io_us"] += now.get("psi_io", 0) - old.get("psi_io", 0)
            entry["oom"] += max(0, now.get("oom", 0) - old.get("oom", 0))
    out = {}
    for name, kinds in found.items():
        out[name] = {}
        for kind, entry in kinds.items():
            time = entry["seconds"]
            out[name][kind] = {
                "mem_mean": int(entry["mem_sum"] / entry["n"]), "mem_max": entry["mem_max"],
                "own_max": entry["own_max"],            # the programs' own memory, without cached files
                "peak": entry["peak"], "swap_max": entry["swap_max"], "pids_max": entry["pids_max"],
                "lim": entry["lim"], "pids_lim": entry["pids_lim"], "oom": entry["oom"],
                "cores": round(entry["cpu_us"] / 1e6 / time, 3) if time else None,
                "cores_max": round(entry["cores_max"], 3) if time else None,
                "read_mb_day": round(entry["io_r"] / MIB * 86400 / time, 1) if time else None,
                "written_mb_day": round(entry["io_w"] / MIB * 86400 / time, 1) if time else None,
                "stall_mem_s_hour": round(entry["stall_mem_us"] / 1e6 * 3600 / time, 2) if time else None,
                "stall_cpu_s_hour": round(entry["stall_cpu_us"] / 1e6 * 3600 / time, 2) if time else None,
                "stall_io_s_hour": round(entry["stall_io_us"] / 1e6 * 3600 / time, 2) if time else None,
            }
    return out


def suggest(numbers):
    """The limits a room's service should get after what was seen of it."""
    high = max(numbers.get("peak", 0), numbers.get("mem_max", 0))
    memory = max(64, int(math.ceil(high * MARGIN / (64 * MIB))) * 64)
    pids = 64
    while pids < 2 * max(1, numbers.get("pids_max", 0)):
        pids *= 2
    return {"mem_mb": memory, "pids": pids}


def _size(value):
    if value is None:
        return "?"
    return "%.1f GB" % (value / GIB) if value >= GIB else "%d MB" % round(value / MIB)


def advice(found, quality):
    """The sentences."""
    say = []

    def add(about, level_, sentence):
        say.append({"about": about, "level": level_, "sentence": sentence})

    crawl, base = found["house"].get("crawl"), found["house"].get("baseline")
    since_boot = found.get("before") == "since_boot"
    then, usual = ("at the room's first start", "on average before the room") if since_boot else (
        "in the baseline", "in the baseline")
    hours = crawl["hours"] if crawl else 0
    trips, latched = found["breaker"]["opened"], found["breaker"]["latched"]
    if hours < EARLY_HOURS:
        add("verdict", "note", "Too early to say: the crawl has run for %.1f h, and nothing is concluded from "
            "fewer than %d." % (hours, EARLY_HOURS))
        found["fits"] = "early"
    elif trips:
        reasons = ", ".join("%s %d" % (name, count) for name, count in sorted(found["breaker"]["reasons"].items()))
        add("verdict", "warn", "As it is, the room does not fit the server: the breaker opened %d time(s) in "
            "%.0f h of crawl (%s)%s." % (trips, hours, reasons,
                                         "; it latched, and the operator had to release it" if latched else ""))
        found["fits"] = "no"
    elif ((crawl.get("stall_mem_full") or 0) >= STALL_STRAINED
          or (crawl.get("headroom_min") is not None and crawl["headroom_min"] < HEADROOM_STRAINED)):
        add("verdict", "warn", "The room runs, but the server is strained: all of it stood still for memory "
            "%.2f %% of the time, and free memory and swap fell to %.0f %% of the whole."
            % (crawl.get("stall_mem_full") or 0, 100 * (crawl.get("headroom_min") or 0)))
        found["fits"] = "strained"
    else:
        add("verdict", "ok", "The room fits the server as it is: the breaker never opened in %.0f h of crawl, "
            "and the server stood still for memory %.2f %% of the time." % (hours, crawl.get("stall_mem_full") or 0))
        found["fits"] = "yes"
    if crawl and base and base.get("swap_used_mean") is not None and crawl.get("swap_used_mean") is not None:
        add("memory", "note", "Swap in use: %s %s, %s with the crawl (highest %s); memory still "
            "free: %s against %s." % (_size(base["swap_used_mean"]), then, _size(crawl["swap_used_mean"]),
                                      _size(crawl.get("swap_used_max")), _size(crawl.get("mem_avail_mean")),
                                      _size(base.get("mem_avail_mean"))))
    wanted = 0
    for name in ROOM:
        seen = found["room"].get(name, {}).get("crawl")
        if seen:
            limits = suggest(seen)
            found["room"][name]["suggest"] = limits
            wanted += limits["mem_mb"]
    if wanted and hours >= EARLY_HOURS:
        parts = ", ".join("%s %d MB" % (name, found["room"][name]["suggest"]["mem_mb"]) for name in ROOM
                          if "suggest" in found["room"].get(name, {}))
        add("limits", "note", "Limits for after the measuring phase (the highest memory seen plus %d %%): %s; "
            "%d MB in all." % (round((MARGIN - 1) * 100), parts, wanted))
    if crawl and (crawl.get("cpu_busy") or 0) >= CPU_FULL:
        add("processor", "warn", "The processors were busy %.0f %% of the time with the crawl (%.0f %% %s): "
            "the processor is what holds the crawl back. A lower DHT_CRAWLER_SCALING_FACTOR or "
            "fewer SWARM_PROBE_CHECKS takes less." % (crawl["cpu_busy"], (base or {}).get("cpu_busy") or 0, usual))
    elif crawl and crawl.get("cpu_busy") is not None:
        add("processor", "ok", "The processors were busy %.0f %% of the time with the crawl (%.0f %% %s)."
            % (crawl["cpu_busy"], (base or {}).get("cpu_busy") or 0, usual))
    way = found["tunnel"].get("crawl")
    if way and way.get("table_max") and way.get("table_limit"):
        full = way["table_max"] / way["table_limit"]
        add("tunnel", "warn" if full >= TABLE_FULL else "ok",
            "The tunnel's connection table held up to %d of %d entries%s; %s Mbit/s on average, %s in the "
            "busiest hour, %s GB a day." % (
                way["table_max"], way["table_limit"],
                " (nearly full: connections are dropped beyond it, the Manga room's too)"
                if full >= TABLE_FULL else "", way.get("mbit_down") and round(way["mbit_down"] + (way["mbit_up"] or 0), 2),
                way.get("mbit_busiest_hour"), way.get("gb_day")))
    pipe = found["others"].get(TUNNEL, {}).get("crawl")
    if pipe and pipe.get("lim") and pipe["mem_max"] / pipe["lim"] >= NEAR_LIMIT:
        add("tunnel", "warn", "The tunnel's own container reached %s of its %s limit. That limit is part of "
            "the house's frozen settings: yours to change." % (_size(pipe["mem_max"]), _size(pipe["lim"])))
    payers = []
    for name, kinds in found["others"].items():
        before, during = kinds.get("baseline"), kinds.get("crawl")
        if not (before and during) or before.get("stall_mem_s_hour") is None or during.get("stall_mem_s_hour") is None:
            continue
        more = (during["stall_mem_s_hour"] - before["stall_mem_s_hour"]
                + (during.get("stall_cpu_s_hour") or 0) - (before.get("stall_cpu_s_hour") or 0))
        if more >= STALL_MORE:
            payers.append((more, name))
    if payers:
        add("others", "warn", "Rooms that stood still more since the crawl runs (seconds an hour, waiting for "
            "memory or a processor): %s." % ", ".join("%s +%.0f" % (name, more) for more, name in sorted(payers, reverse=True)[:8]))
    elif base and crawl and hours >= EARLY_HOURS:
        add("others", "ok", "No other room stood still noticeably more than %s." % (
            "it did on average before the room" if since_boot else "in the baseline"))
    store = found.get("index")
    if store and store.get("bytes_day"):
        add("storage", "note", "The index grows %s a day (%s a torrent): a generation lasts about %s days "
            "under the cap%s." % (_size(store["bytes_day"]), _size(store.get("bytes_per_torrent")),
                                  store.get("days_per_generation", "?"),
                                  "; an archive is %.1f %% of its database" % (100 * store["archive_share"])
                                  if store.get("archive_share") else ""))
    if quality:
        audit, claimed = quality["audit"], quality["claim"]["claimed"]
        if audit["n"] >= 30:
            add("quality", "note", "Of %d torrents drawn by chance, %.0f %% had a seed that answered (between "
                "%.0f and %.0f %%)." % (audit["n"], 100 * audit["share"], 100 * audit["low"], 100 * audit["high"]))
        if claimed["n"] >= 30:
            add("quality", "warn" if claimed["share"] < 0.5 else "note",
                "Where the index itself claims seeders, %.0f %% really had one (%d checked): %.0f of 100 such "
                "answers would have been dead ends." % (100 * claimed["share"], claimed["n"],
                                                        100 * (1 - claimed["share"])))
        keep = [row["bucket"] for row in quality["decay"] if row["n"] >= 20 and row["share"] >= KEEP_SHARE]
        drop = [row["bucket"] for row in quality["decay"] if row["n"] >= 20 and row["share"] < KEEP_SHARE]
        if keep or drop:
            add("quality", "note", "A verdict \"seeded\" still held in at least %d of 100 cases when it was %s old%s."
                % (round(KEEP_SHARE * 100), keep[-1] if keep else "no age measured so far",
                   "; it held less often from %s on: recheck before that" % drop[0] if drop else ""))
    return say


def build(rollups, host_lines, events, history, cap_bytes, step, quality=None, before=None, host_before=None):
    """Everything above as one dictionary. `before` and `host_before` are the
    two pictures of the room's first start (the room's and the sampler's)."""
    by_hour, sets = classes(rollups)
    seen = containers(host_lines, by_hour)
    kind = "measured" if sets["baseline"] else "none"
    opened = [event for event in events if event.get("kind") == "breaker_open"]
    reasons = {}
    for event in opened:
        reasons[event.get("reason", "?")] = reasons.get(event.get("reason", "?"), 0) + 1
    found = {
        "from": rollups[0]["t"] if rollups else None, "to": rollups[-1].get("end") if rollups else None,
        "hours": {kind: round(seconds_of(lines, step) / 3600.0, 1) for kind, lines in sets.items()},
        "house": {kind: house(sets[kind], step) for kind in ("baseline", "crawl") if sets[kind]},
        "tunnel": {kind: tunnel(sets[kind], step) for kind in ("baseline", "crawl") if sets[kind]},
        "crawler": crawler(sets["crawl"], step),
        "index": index(sets["crawl"] + sets["held"], step, cap_bytes, history),
        "room": {name: seen[name] for name in ROOM if name in seen},
        "others": {name: kinds for name, kinds in seen.items() if name not in ROOM},
        "breaker": {"opened": len(opened), "reasons": reasons,
                    "latched": sum(1 for event in events if event.get("kind") == "breaker_latch")},
        "host_lines": len(host_lines),
    }
    if kind == "none":
        # no baseline hours: the "before" is what was counted before the room's first start
        sample = before.get("sample") if isinstance(before, dict) else None
        # only plain numbers count: the picture is a file the room wrote long ago
        sample = {name: value for name, value in sample.items() if isinstance(value, (int, float))
                  and not isinstance(value, bool)} if isinstance(sample, dict) else None
        told = house_before(sample) if sample else None
        if told is not None:
            found["house"]["baseline"], kind = told, "since_boot"
        for name, numbers in ((host_before or {}).get("c") or {}).items():
            was = container_before(numbers) if name not in ROOM else None
            if was is not None and "baseline" not in found["others"].get(name, {"baseline": 1}):
                found["others"][name]["baseline"] = was
    found["before"] = kind
    found["advice"] = advice(found, quality)
    return found
