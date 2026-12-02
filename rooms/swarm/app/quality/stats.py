# rooms/swarm/app/quality/stats.py — how good the index is, counted from
# the checks the room made (swarm.checks) and the verdicts it holds
# (swarm.health).
#
# The numbers that answer "does the index say alive where there is a dead
# end":
#   audit    of torrents drawn by chance from the whole index, the share
#            with a seed that answered: how much of the index is alive at
#            all. With the range in which the true share lies (95 of 100
#            times; few checks give a wide range).
#   claim    of the torrents for which the index itself claims seeders,
#            the share that really had one: how far the index's own
#            "seeders" number can be believed. And the other way round:
#            torrents with a seed for which the index claims none.
#   decay    of torrents the room called seeded, the share still seeded
#            when looked at again, by the age of the old verdict: how long
#            a verdict stays true. This table shows whether the recheck
#            steps (verdict.py) fit.
#   revival  the same for torrents the room found without a seed: how
#            often such a torrent has one again.
#   by_age   the share with a seed by the torrent's own age in the index.
# Everything is a count; no row of a torrent leaves this file.

import math

AGE_BUCKETS = ((6 * 3600, "under 6 h"), (24 * 3600, "6 to 24 h"), (3 * 86400, "1 to 3 days"),
               (7 * 86400, "3 to 7 days"), (None, "over 7 days"))
TORRENT_BUCKETS = ((3600, "under 1 h"), (86400, "1 to 24 h"), (7 * 86400, "1 to 7 days"), (None, "over 7 days"))

_AUDIT = ("SELECT state, count(*) FROM swarm.checks WHERE kind = 2"
          " AND at > now() - make_interval(secs => $1::float8) GROUP BY state")
_CLAIM = ("SELECT coalesce(claim_seeders, 0) > 0, state = 1, count(*) FROM swarm.checks WHERE kind IN (2, 4)"
          " AND at > now() - make_interval(secs => $1::float8) GROUP BY 1, 2")
_AGAIN = ("SELECT CASE WHEN prev_age_s < 21600 THEN 0 WHEN prev_age_s < 86400 THEN 1 WHEN prev_age_s < 259200"
          " THEN 2 WHEN prev_age_s < 604800 THEN 3 ELSE 4 END, prev_state = 1, state = 1, count(*)"
          " FROM swarm.checks WHERE prev_state IS NOT NULL AND kind IN (1, 2)"
          " AND at > now() - make_interval(secs => $1::float8) GROUP BY 1, 2, 3")
_BY_AGE = ("SELECT CASE WHEN torrent_age_s < 3600 THEN 0 WHEN torrent_age_s < 86400 THEN 1"
           " WHEN torrent_age_s < 604800 THEN 2 ELSE 3 END, state = 1, count(*) FROM swarm.checks"
           " WHERE kind IN (0, 2) AND torrent_age_s IS NOT NULL"
           " AND at > now() - make_interval(secs => $1::float8) GROUP BY 1, 2")
_COST = ("SELECT count(*), coalesce(avg(took_ms), 0)::float8, coalesce(sum(tried), 0), coalesce(sum(connected), 0),"
         " coalesce(sum(refused), 0), coalesce(sum(peers_found), 0) FROM swarm.checks"
         " WHERE at > now() - make_interval(secs => $1::float8)")
_HEALTH = ("SELECT state, count(*), count(*) FILTER (WHERE state <> 1 AND misses >= $1::int AND"
           " (seeded_at IS NULL OR seeded_at < now() - make_interval(secs => $2::float8))),"
           " count(*) FILTER (WHERE next_check_at <= now()) FROM swarm.health GROUP BY state")
_TORRENTS = "SELECT reltuples::bigint FROM pg_class WHERE oid = 'public.torrents'::regclass"


def interval(hits, total, z=1.96):
    """The range the true share lies in (Wilson), as (low, high); (0, 1) without a count."""
    if total <= 0:
        return 0.0, 1.0
    share = hits / total
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    low = (share + z * z / (2 * total) - spread) / (1 + z * z / total)
    high = (share + z * z / (2 * total) + spread) / (1 + z * z / total)
    return max(0.0, round(low, 4)), min(1.0, round(high, 4))


def _share(hits, total):
    low, high = interval(hits, total)
    return {"n": total, "hits": hits, "share": round(hits / total, 4) if total else None, "low": low, "high": high}


def read(conn, seconds, dead_misses, dead_after):
    """The counts of the last `seconds`."""
    window = float(seconds)
    by_state = {state: count for state, count in conn.query(_AUDIT, (window,)).rows}
    audit = _share(by_state.get(1, 0), sum(by_state.values()))
    audit["by_state"] = {str(state): count for state, count in sorted(by_state.items())}
    claim = {(bool(claimed), bool(seeded)): count for claimed, seeded, count in conn.query(_CLAIM, (window,)).rows}
    claimed = claim.get((True, True), 0) + claim.get((True, False), 0)
    unclaimed = claim.get((False, True), 0) + claim.get((False, False), 0)
    decay = [[0, 0] for _ in AGE_BUCKETS]
    revival = [[0, 0] for _ in AGE_BUCKETS]
    for bucket, was_seeded, seeded, count in conn.query(_AGAIN, (window,)).rows:
        target = decay if was_seeded else revival
        target[bucket][1] += count
        target[bucket][0] += count if seeded else 0
    by_age = [[0, 0] for _ in TORRENT_BUCKETS]
    for bucket, seeded, count in conn.query(_BY_AGE, (window,)).rows:
        by_age[bucket][1] += count
        by_age[bucket][0] += count if seeded else 0
    checks, took, tried, connected, refused, found = conn.query(_COST, (window,)).one()
    health = {"checked": 0, "dead": 0, "due": 0, "by_state": {}}
    for state, count, dead, due in conn.query(_HEALTH, (dead_misses, float(dead_after))).rows:
        health["by_state"][str(state)] = count
        health["checked"] += count
        health["dead"] += dead
        health["due"] += due
    torrents = max(0, conn.query(_TORRENTS).value(0) or 0)
    return {
        "window_s": int(window), "torrents": torrents, "health": health,
        "coverage": round(min(1.0, health["checked"] / torrents), 4) if torrents else None,
        "audit": audit,
        "claim": {"claimed": _share(claim.get((True, True), 0), claimed),
                  "unclaimed": _share(claim.get((False, True), 0), unclaimed)},
        "decay": [dict(_share(hits, total), bucket=AGE_BUCKETS[i][1]) for i, (hits, total) in enumerate(decay)],
        "revival": [dict(_share(hits, total), bucket=AGE_BUCKETS[i][1]) for i, (hits, total) in enumerate(revival)],
        "by_age": [dict(_share(hits, total), bucket=TORRENT_BUCKETS[i][1]) for i, (hits, total) in enumerate(by_age)],
        "cost": {"checks": checks, "took_ms": round(took), "tried": tried,
                 "answered_share": round(connected / tried, 4) if tried else None,
                 "refused_share": round(refused / tried, 4) if tried else None,
                 "peers_per_check": round(found / checks, 2) if checks else None},
    }
