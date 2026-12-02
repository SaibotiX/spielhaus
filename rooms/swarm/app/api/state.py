# rooms/swarm/app/api/state.py — what the room is doing and what it measured:
# the calls behind the page's "Now" and "Findings" views.
#
#   GET /swarm/api/state           the phase, the valve, the breaker, the
#                                  generation, the newest numbers, the
#                                  archives and the history
#   GET /swarm/api/series?hours=   the last hours of a few numbers, for the
#                                  page's small charts (from memory)
#   GET /swarm/api/quality?hours=  the quality counts (quality/stats.py)
#   GET /swarm/api/findings?days=  the notebook read and judged
#                                  (measure/findings.py), with the quality
#                                  counts of the same days
#   GET /swarm/api/events          the newest events
# Counts, sizes and states only: no call here names a torrent. The two
# heavy ones (quality, findings) are kept for a minute.

import threading
import time

from core.web import HttpError, Route, json_response
from db import pg
from keeper import archive
from measure import findings as findingsmod
from measure import hostfiles
from quality import stats as statsmod
from quality import verdict

SERIES = ("mem_avail", "swap_free", "psi_mem_full60", "psi_mem_some60", "psi_cpu_some60", "psi_io_some60",
          "load1", "ct", "db_bytes", "wal_bytes", "n_torrents", "bm_rss", "bm_torrents", "bm_q_pending",
          "tun_rx", "tun_tx", "cpu_busy_j", "cpu_total_j", "probe_checks", "probe_nodes", "self_mem")
KEEP_SECONDS = 60


class _Kept:
    """An answer that costs something, kept for a minute per question."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept = {}

    def get(self, key, make):
        with self._lock:
            kept = self._kept.get(key)
            if kept is not None and time.monotonic() - kept[0] < KEEP_SECONDS:
                return kept[1]
        value = make()
        with self._lock:
            self._kept[key] = (time.monotonic(), value)
            for old in [k for k, v in self._kept.items() if time.monotonic() - v[0] > 10 * KEEP_SECONDS]:
                del self._kept[old]
        return value


def number(req, name, default, low, high):
    values = req.query.get(name)
    if not values:
        return default
    text = values[0]
    if not (text.isascii() and text.isdigit()) or len(text) > 6 or not low <= int(text) <= high:
        raise HttpError(400)
    return int(text)


def routes(app):
    kept = _Kept()

    def state(req):
        st, keeper, settings = app.state, app.keeper, app.settings
        latest = app.recorder.latest or {}
        return json_response({
            "now": int(app.now()), "phase": st.phase, "valve": list(keeper.decision),
            "generation": st.generation, "generation_started": st.generation_started,
            "baseline_until": st.baseline_until, "operator_hold": st.operator_hold,
            "rotation": st.rotation and {"step": st.rotation["step"], "reason": st.rotation["reason"],
                                         "began": st.rotation["began"]},
            "breaker": dict(app.breaker.snapshot(), pressure_open=app.breaker.limits.pressure_open,
                            headroom_open=app.breaker.limits.headroom_open),
            "schema_ok": keeper.schema_ok, "schema_missing": len(keeper.schema_missing),
            "cap_bytes": settings.cap_bytes, "archive_budget": settings.archive_budget,
            "disk_floor": settings.disk_floor, "sample_seconds": settings.sample_seconds,
            "latest": {name: value for name, value in latest.items() if not isinstance(value, str)},
            "prober": {"seen": int(app.door.stats_at), "paused": app.scheduler.paused},
            "archives": [{"generation": meta["generation"], "torrents": meta.get("torrents"),
                          "checks": meta.get("checks"), "bytes": archive.size_of(meta),
                          "db_bytes": meta.get("db_bytes"), "ended": meta.get("ended")}
                         for meta in archive.listing(settings.archive_dir)],
            "history": st.history[-12:], "merge": app.merge_state,
        })

    def series(req):
        hours = number(req, "hours", 1, 1, 5)
        samples = app.recorder.recent(hours * 3600)
        stride = max(1, len(samples) // 240)
        samples = samples[::stride]
        return json_response({"t": [sample["t"] for sample in samples],
                              "v": {name: [sample.get(name) for sample in samples] for name in SERIES}})

    def quality_of(seconds):
        try:
            with app.pool.conn() as conn:
                return statsmod.read(conn, seconds, verdict.DEAD_MISSES, verdict.DEAD_AFTER)
        except (pg.PgError, pg.PgGone):
            return None

    def quality(req):
        hours = number(req, "hours", 24, 1, 24 * 60)
        found = kept.get(("quality", hours), lambda: quality_of(hours * 3600))
        if found is None:
            raise HttpError(503, "no_index", "The index is not there right now (starting, or between two generations).")
        return json_response(found)

    def findings(req):
        days = number(req, "days", 14, 1, 60)

        def make():
            since = app.now() - days * 86400
            return findingsmod.build(
                app.recorder.rollups(since), hostfiles.read(app.settings.host_dir, since),
                app.events.since(since), app.state.history, app.settings.cap_bytes,
                app.settings.sample_seconds, quality_of(days * 86400), app.before(),
                hostfiles.before(app.settings.host_dir))
        return json_response(kept.get(("findings", days), make))

    def events(req):
        return json_response({"events": app.events.last(100)})

    return [
        Route("GET", r"/swarm/api/state", state, "any"),
        Route("GET", r"/swarm/api/series", series, "any"),
        Route("GET", r"/swarm/api/quality", quality, "any"),
        Route("GET", r"/swarm/api/findings", findings, "any"),
        Route("GET", r"/swarm/api/events", events, "any"),
    ]
