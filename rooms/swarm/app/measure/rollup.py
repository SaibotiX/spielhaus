# rooms/swarm/app/measure/rollup.py — makes one line an hour out of the
# samples of that hour, so that a month can be read in a moment.
#
# A number is either a level (memory in use, the length of a queue): the
# hour keeps its lowest, mean and highest value; or a counter that only
# ever grows (bytes sent, processor seconds, torrents written): the hour
# keeps how much it grew. A counter that fell started again from zero (the
# program or the server restarted): its new value is the growth.
# COUNTERS names the counters; every other number is a level. Text values
# (the phase, the valve) are kept as the value most samples had.

COUNTERS = frozenset((
    "cpu_total_j", "cpu_busy_j", "cpu_iowait_j", "cpu_steal_j", "pswpin", "pswpout", "pgmajfault", "oom_kill",
    "tun_rx", "tun_rxp", "tun_tx", "tun_txp", "self_cpu_us",
    "psi_mem_some_us", "psi_mem_full_us", "psi_cpu_some_us", "psi_cpu_full_us", "psi_io_some_us", "psi_io_full_us",
    "bm_cpu_s", "bm_torrents", "bm_sources", "bm_dht_ok", "bm_dht_err", "bm_meta_ok", "bm_meta_err",
    "db_xact", "db_tup_ins", "db_tup_upd", "db_tup_del", "db_blks_read", "db_blks_hit", "db_temp_bytes",
    "probe_sent", "probe_answered", "probe_checks", "probe_void", "probe_errors",
    "qc_written", "qc_void", "qc_handed", "qc_dropped", "qc_skipped_first",
))


def growth(values):
    """How much a counter grew over a run of its values."""
    total, last = 0, None
    for value in values:
        if last is not None:
            total += value - last if value >= last else value
        last = value
    return total


def roll(samples):
    """One line for a run of samples (dictionaries with "t" and flat values)."""
    if not samples:
        return None
    levels, counters, words = {}, {}, {}
    for sample in samples:
        for name, value in sample.items():
            if name == "t":
                continue
            if isinstance(value, str):
                words.setdefault(name, {}).setdefault(value, 0)
                words[name][value] += 1
            elif isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            elif name in COUNTERS:
                counters.setdefault(name, []).append(value)
            else:
                levels.setdefault(name, []).append(value)
    return {
        "t": samples[0]["t"], "end": samples[-1]["t"], "n": len(samples),
        "g": {name: [min(values), round(sum(values) / len(values), 3), max(values)]
              for name, values in levels.items()},
        "c": {name: growth(values) for name, values in counters.items()},
        "w": {name: max(counts, key=counts.get) for name, counts in words.items()},
    }
