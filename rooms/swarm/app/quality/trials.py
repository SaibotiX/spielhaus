# rooms/swarm/app/quality/trials.py — a trial: try the index now and see
# what its answers are worth.
#
# Two kinds:
#   sample   draw `n` torrents from the whole index by chance and check
#            every one of them right away. Says how much of the index is
#            alive today and how far its own "seeders" number can be
#            believed, on torrents nobody picked.
#   search   run searches as somebody would type them, take the first `top`
#            answers twice (once in the order of the index's own claim,
#            once in the room's order) and check them all. Says what a
#            person, or a program that believes the index, would have got:
#            how many of the first answers are dead ends.
# A trial's checks jump the queue and are written into swarm.checks like
# every other check (kind "trial", with the trial's number). Its summary,
# counts only, is kept in the room's own small database, which outlives a
# generation of the index: so trials can be compared across generations.
# The searches a trial ran are kept as they were typed; the room shows
# them only behind its login.

import json
import os
import statistics

from db import pg
from db.schema import SEEDED, TRIAL
from index import search as searchmod

TRIAL_SECONDS = 900
MAX_SAMPLE = 500
MAX_QUERIES = 20
MAX_TOP = 50

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS trials (id INTEGER PRIMARY KEY AUTOINCREMENT, generation INTEGER NOT NULL,"
    " kind TEXT NOT NULL, params TEXT NOT NULL, state TEXT NOT NULL, started REAL NOT NULL, finished REAL,"
    " ticket INTEGER, plan TEXT NOT NULL, summary TEXT)",
)
_SAMPLE = ("SELECT encode(info_hash, 'hex') FROM torrents WHERE info_hash >= $1::bytea"
           " ORDER BY info_hash LIMIT $2::int")
_WRAP = "SELECT encode(info_hash, 'hex') FROM torrents ORDER BY info_hash LIMIT $1::int"


class BadTrial(ValueError):
    """What was asked for is no trial."""


def _counts(results):
    """The summary of a set of check results ({hash: stored numbers or None})."""
    done = [result for result in results if result is not None]
    claimed = [result for result in done if (result["claim_seeders"] or 0) > 0]
    unclaimed = [result for result in done if not (result["claim_seeders"] or 0) > 0]
    by_state = {}
    for result in done:
        by_state[str(result["state"])] = by_state.get(str(result["state"]), 0) + 1
    return {
        "asked": len(results), "checked": len(done), "void": len(results) - len(done),
        "seeded": sum(1 for result in done if result["state"] == SEEDED), "by_state": by_state,
        "claimed": len(claimed), "claimed_seeded": sum(1 for result in claimed if result["state"] == SEEDED),
        "unclaimed": len(unclaimed), "unclaimed_seeded": sum(1 for r in unclaimed if r["state"] == SEEDED),
        "took_ms": int(statistics.median(result["took_ms"] for result in done)) if done else None,
    }


class Trials:
    def __init__(self, store, pool, scheduler, generation, now):
        store.ensure(SCHEMA)
        self._store = store
        self._pool = pool
        self._scheduler = scheduler
        self._generation = generation      # a function: the generation now
        self._now = now

    # --- starting ---------------------------------------------------------------------
    def start(self, params):
        """Begin a trial; answers its number."""
        kind = params.get("kind")
        if kind == "sample":
            count = params.get("n", 100)
            if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= MAX_SAMPLE:
                raise BadTrial("n")
            clean = {"kind": "sample", "n": count}
            plan = {"sample": self._draw(count)}
        elif kind == "search":
            queries, top = params.get("queries"), params.get("top", 10)
            if (not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES
                    or not all(isinstance(query, str) and query.strip() and len(query) <= searchmod.MAX_QUERY
                               for query in queries)
                    or not isinstance(top, int) or isinstance(top, bool) or not 1 <= top <= MAX_TOP):
                raise BadTrial("queries")
            clean = {"kind": "search", "queries": [query.strip() for query in queries], "top": top}
            plan = {}
            with self._pool.conn() as conn:
                for index, query in enumerate(clean["queries"]):
                    plan[str(index)] = {
                        order: [row["h"] for row in searchmod.search(conn, query, order, top)[1]]
                        for order in ("claim", "quality")}
        else:
            raise BadTrial("kind")
        hashes = sorted({h for part in plan.values() for h in
                         (part if isinstance(part, list) else part["claim"] + part["quality"])})
        with self._store.tx() as tx:
            number = tx.execute(
                "INSERT INTO trials (generation, kind, params, state, started, plan) VALUES (?, ?, ?, ?, ?, ?)",
                (self._generation(), clean["kind"], json.dumps(clean), "running", self._now(),
                 json.dumps(plan))).lastrowid
        ticket = self._scheduler.ask(hashes, kind=TRIAL, trial=number)
        with self._store.tx() as tx:
            tx.execute("UPDATE trials SET ticket = ? WHERE id = ?", (ticket.number, number))
        return number

    def _draw(self, count):
        with self._pool.conn() as conn:
            rows = conn.query(_SAMPLE, (os.urandom(20), count)).rows
            if len(rows) < count:
                seen = {row[0] for row in rows}
                rows += [row for row in conn.query(_WRAP, (count,)).rows if row[0] not in seen]
        return [row[0] for row in rows[:count]]

    # --- finishing --------------------------------------------------------------------
    def settle(self):
        """Close every running trial whose checks are all back, or whose time is up."""
        closed = []
        for row in self._store.all("SELECT id, kind, started, ticket, plan FROM trials WHERE state = 'running'"):
            ticket = self._scheduler.ticket(row["ticket"]) if row["ticket"] is not None else None
            late = self._now() - row["started"] > TRIAL_SECONDS
            if ticket is not None and not ticket.finished() and not late:
                continue
            results = dict(ticket.results) if ticket is not None else {}
            plan = json.loads(row["plan"])
            if row["kind"] == "sample":
                summary = _counts([results.get(info_hash) for info_hash in plan["sample"]])
            else:
                summary = {"queries": [], "claim": None, "quality": None}
                every = {"claim": [], "quality": []}
                for index in sorted(plan, key=int):
                    entry = {}
                    for order in ("claim", "quality"):
                        got = [results.get(info_hash) for info_hash in plan[index][order]]
                        every[order] += got
                        entry[order] = _counts(got)
                    summary["queries"].append(entry)
                summary["claim"], summary["quality"] = _counts(every["claim"]), _counts(every["quality"])
            summary["complete"] = ticket is not None and ticket.finished()
            with self._store.tx() as tx:
                tx.execute("UPDATE trials SET state = 'done', finished = ?, summary = ? WHERE id = ?",
                           (self._now(), json.dumps(summary), row["id"]))
            closed.append(row["id"])
        return closed

    # --- reading ----------------------------------------------------------------------
    def progress(self, row):
        ticket = self._scheduler.ticket(row["ticket"]) if row["ticket"] is not None else None
        if ticket is None:
            return None
        return {"waiting": len(ticket.waiting), "done": len(ticket.results)}

    def listing(self, limit=30):
        found = []
        for row in self._store.all("SELECT * FROM trials ORDER BY id DESC LIMIT ?", (limit,)):
            found.append({"id": row["id"], "generation": row["generation"], "kind": row["kind"],
                          "params": json.loads(row["params"]), "state": row["state"], "started": row["started"],
                          "finished": row["finished"],
                          "summary": json.loads(row["summary"]) if row["summary"] else None,
                          "progress": self.progress(row) if row["state"] == "running" else None})
        return found

    def rows(self, number):
        """The torrents of one trial with what its checks found (names: for the page only)."""
        row = self._store.one("SELECT plan FROM trials WHERE id = ?", (number,))
        if row is None:
            return None
        plan = json.loads(row["plan"])
        try:
            with self._pool.conn() as conn:
                return conn.query(
                    "SELECT encode(c.info_hash, 'hex'), t.name, t.size, c.state, c.seeds, c.connected, c.tried,"
                    " c.peers_found, c.claim_seeders, c.claim_leechers, c.best_have, c.took_ms"
                    " FROM swarm.checks c LEFT JOIN torrents t ON t.info_hash = c.info_hash"
                    " WHERE c.trial = $1::int ORDER BY c.id LIMIT 2000", (number,)).rows, plan
        except (pg.PgError, pg.PgGone):
            return [], plan
