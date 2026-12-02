# rooms/swarm/app/quality/schedule.py — which torrents the prober checks
# next, and what becomes of each check's numbers.
#
# Work is handed out in this order:
#   asked    what somebody asked for on the page (a search's results, a
#            trial): at once, before everything else
#   audit    torrents drawn from the whole index by chance, whatever the
#            room thinks of them: `audit_per_hour` of them an hour and no
#            more (a prober with nothing else to do would otherwise audit
#            without end), so that the counts in stats.py speak for the
#            whole index and not only for what happened to be checked
#   first    torrents the crawler found FIRST_AFTER ago and nobody looked
#            at yet, in the order they came. At discovery every torrent has
#            a peer (bitmagnet fetched its description from one); half an
#            hour later is the first time worth knowing. When the prober
#            cannot keep up, the oldest are skipped and counted.
#   recheck  torrents whose next check is due (verdict.py)
# A check in flight is remembered for FLIGHT_SECONDS, so the same torrent is
# not handed out twice; a job that never comes back is simply due again.
# A statement the database refuses is counted (`errors`): the notebook
# shows a scheduler that hands out nothing for that reason.
#
# done() writes one row into swarm.checks for every check and brings
# swarm.health up to date. A check whose DHT walk said nothing (`ok` false)
# writes nothing. Everything the prober hands in is checked again here (the
# prober talks to strangers): a job it was never given is dropped, and so
# is a number outside its range.

import os
import threading
import time

from db import pg
from db.schema import ASK, AUDIT, FIRST, RECHECK, TRIAL
from quality import verdict

FIRST_AFTER = 30 * 60.0
FIRST_LAG_MAX = 3 * 3600.0           # further behind than this: skip to the present
FLIGHT_SECONDS = 180.0
AUDIT_BURST = 20                     # audits that may be handed out at once after a quiet time
TICKET_SECONDS = 3600.0
MAX_TAKE = 200
_LIMITS = {"peers_found": 30000, "tried": 1000, "connected": 1000, "refused": 1000, "seeds": 1000,
           "took_ms": 600000, "dht_seeds": 100000, "dht_peers": 100000, "pieces": 100000000}


class Ticket:
    """What somebody asked for at once, and how far it is."""

    def __init__(self, number, hashes, kind, trial):
        self.number = number
        self.kind = kind
        self.trial = trial
        self.waiting = set(hashes)
        self.results = {}                  # hash -> the stored numbers
        self.made = time.time()

    def finished(self):
        return not self.waiting


def clean_result(given):
    """A check's numbers with every field in its range, or None."""
    if not isinstance(given, dict) or not isinstance(given.get("ok"), bool):
        return None
    clean = {"ok": given["ok"]}
    for name, limit in _LIMITS.items():
        value = given.get(name)
        if value is None and name in ("dht_seeds", "dht_peers", "pieces"):
            clean[name] = None
        elif isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= limit:
            clean[name] = value
        else:
            return None
    for name in ("best_have", "union_have"):
        value = given.get(name)
        if value is None:
            clean[name] = None
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= value <= 1.0:
            clean[name] = float(value)
        else:
            return None
    if clean["connected"] > clean["tried"] or clean["seeds"] > clean["connected"]:
        return None
    return clean


class Scheduler:
    """The queue of asked checks, the checks in flight, the writing of results."""

    def __init__(self, pool, now=time.time, audit_per_hour=300):
        self._pool = pool
        self._now = now
        self.audit_per_hour = audit_per_hour
        self._audit_tokens = 0.0
        self._audit_at = now()
        self._lock = threading.Lock()
        self._asked = []                   # (hash, ticket number)
        self._tickets = {}
        self._flying = {}                  # job id -> (hash, kind, ticket number, deadline)
        self._busy = set()                 # hashes in flight
        self._next_id = 1
        self._next_ticket = 1
        self._first_cursor = None          # (created_at epoch, hash) of the last first-check handed out
        self.paused = False
        self.counts = {"handed": 0, "written": 0, "void": 0, "dropped": 0, "skipped_first": 0, "errors": 0}

    # --- asking -------------------------------------------------------------------
    def ask(self, hashes, kind=ASK, trial=None):
        """Queue checks of these torrents (40 hex characters each) before all
        other work; the ticket says how far they are."""
        with self._lock:
            self._forget_old()
            ticket = Ticket(self._next_ticket, hashes, kind, trial)
            self._next_ticket += 1
            self._tickets[ticket.number] = ticket
            self._asked += [(info_hash, ticket.number) for info_hash in ticket.waiting]
            return ticket

    def ticket(self, number):
        with self._lock:
            return self._tickets.get(number)

    def _forget_old(self):
        limit = self._now() - TICKET_SECONDS
        for number in [n for n, t in self._tickets.items() if t.made < limit]:
            del self._tickets[number]
        gone = [job for job, flight in self._flying.items() if flight[3] < self._now()]
        for job in gone:
            self._land(job)

    def _land(self, job):
        flight = self._flying.pop(job, None)
        if flight is not None:
            self._busy.discard(flight[0])
        return flight

    # --- handing out ----------------------------------------------------------------
    def take(self, count):
        """Up to `count` jobs: {"id", "h", "size", "kind"}."""
        count = max(0, min(int(count), MAX_TAKE))
        with self._lock:
            self._forget_old()
            if self.paused or not count:
                return []
            wanted = []                    # (hash, kind, ticket)
            while self._asked and len(wanted) < count:
                info_hash, number = self._asked.pop(0)
                ticket = self._tickets.get(number)
                if ticket is not None and info_hash not in self._busy:
                    wanted.append((info_hash, ticket.kind, number))
                elif ticket is not None:
                    self._asked.append((info_hash, number))
                    break
            room = count - len(wanted)
        sizes = {}
        try:
            with self._pool.conn() as conn:
                if room > 0:
                    wanted += self._routine(conn, room)
                sizes = self._sizes(conn, [item[0] for item in wanted])
        except (pg.PgError, pg.PgGone) as error:
            wanted = [item for item in wanted if item[2] is not None]
            if isinstance(error, pg.PgError):            # a refused statement, not a database that is away
                with self._lock:
                    self.counts["errors"] += 1
        jobs = []
        with self._lock:
            for info_hash, kind, number in wanted:
                if info_hash in self._busy:
                    continue
                if info_hash not in sizes:               # the index does not hold it (any more)
                    ticket = self._tickets.get(number)
                    if ticket is not None:
                        ticket.waiting.discard(info_hash)
                        ticket.results[info_hash] = None
                    continue
                job = self._next_id
                self._next_id += 1
                self._flying[job] = (info_hash, kind, number, self._now() + FLIGHT_SECONDS)
                self._busy.add(info_hash)
                jobs.append({"id": job, "h": info_hash, "size": sizes[info_hash], "kind": kind})
            self.counts["handed"] += len(jobs)
        return jobs

    def _routine(self, conn, room):
        """Audit, first checks and rechecks for `room` free places."""
        found = []
        audits = self._audits(room)
        if audits:
            start = os.urandom(20)
            rows = conn.query("SELECT encode(info_hash, 'hex') FROM torrents WHERE info_hash >= $1::bytea"
                              " ORDER BY info_hash LIMIT $2::int", (start, audits)).rows
            found += [(row[0], AUDIT, None) for row in rows[:audits]]
        half = max(1, (room - len(found)) // 2)
        found += [(info_hash, FIRST, None) for info_hash in self._first(conn, half)]
        rows = conn.query("SELECT encode(info_hash, 'hex') FROM swarm.health WHERE next_check_at <= now()"
                          " ORDER BY next_check_at LIMIT $1::int", (room - len(found) + 20,)).rows
        with self._lock:
            due = [row[0] for row in rows if row[0] not in self._busy]
        taken = {item[0] for item in found}
        found += [(info_hash, RECHECK, None) for info_hash in due if info_hash not in taken][:room - len(found)]
        return found

    def _audits(self, room):
        """How many audits may go out now: the hour's allowance, as it comes in."""
        now = self._now()
        self._audit_tokens = min(float(AUDIT_BURST),
                                 self._audit_tokens + max(0.0, now - self._audit_at) * self.audit_per_hour / 3600.0)
        self._audit_at = now
        count = min(int(self._audit_tokens), room)
        self._audit_tokens -= count
        return count

    def _first(self, conn, room):
        now = self._now()
        if self._first_cursor is None:
            self._first_cursor = (now - FIRST_AFTER, "00" * 20)
        if now - FIRST_AFTER - self._first_cursor[0] > FIRST_LAG_MAX:
            skipped = conn.query(
                "SELECT count(*) FROM torrents t WHERE t.created_at > to_timestamp($1::float8)"
                " AND t.created_at <= to_timestamp($2::float8) AND NOT EXISTS"
                " (SELECT 1 FROM swarm.health h WHERE h.info_hash = t.info_hash)",
                (self._first_cursor[0], now - FIRST_AFTER - FIRST_LAG_MAX / 2)).value(0)
            self.counts["skipped_first"] += skipped
            self._first_cursor = (now - FIRST_AFTER - FIRST_LAG_MAX / 2, "00" * 20)
        rows = conn.query(
            "SELECT encode(t.info_hash, 'hex'), extract(epoch from t.created_at)::float8 FROM torrents t"
            " WHERE (t.created_at, t.info_hash) > (to_timestamp($1::float8), decode($2, 'hex'))"
            " AND t.created_at <= to_timestamp($3::float8)"
            " AND NOT EXISTS (SELECT 1 FROM swarm.health h WHERE h.info_hash = t.info_hash)"
            " ORDER BY t.created_at, t.info_hash LIMIT $4::int",
            (self._first_cursor[0], self._first_cursor[1], now - FIRST_AFTER, room)).rows
        if rows:
            self._first_cursor = (rows[-1][1], rows[-1][0])
        return [row[0] for row in rows]

    @staticmethod
    def _sizes(conn, hashes):
        if not hashes:
            return {}
        rows = conn.query("SELECT encode(info_hash, 'hex'), size FROM torrents WHERE info_hash IN"
                          " (SELECT decode(h, 'hex') FROM unnest(string_to_array($1, ',')) AS h)",
                          (",".join(hashes),)).rows
        return {row[0]: row[1] for row in rows}

    # --- taking back ----------------------------------------------------------------
    def done(self, results):
        """Write what the prober saw; answers how many checks were written."""
        written = 0
        for given in results if isinstance(results, list) else ():
            job = given.get("id") if isinstance(given, dict) else None
            with self._lock:
                flight = self._land(job) if isinstance(job, int) and not isinstance(job, bool) else None
            clean = clean_result(given)
            if flight is None or clean is None:
                with self._lock:
                    self.counts["dropped"] += 1
                continue
            info_hash, kind, number, _deadline = flight
            stored = None
            if clean["ok"]:
                ticket = self.ticket(number) if number is not None else None
                try:
                    with self._pool.conn() as conn:
                        stored = write_check(conn, info_hash, kind, ticket.trial if ticket else None, clean)
                except (pg.PgError, pg.PgGone):
                    stored = None
            with self._lock:
                self.counts["written" if stored else "void"] += 1
                ticket = self._tickets.get(number)
                if ticket is not None:
                    ticket.waiting.discard(info_hash)
                    ticket.results[info_hash] = stored
            written += 1 if stored else 0
        return written

    def flying(self):
        with self._lock:
            return len(self._flying)

    def reset(self):
        """Forget everything about the index that was (a new generation began)."""
        with self._lock:
            self._asked, self._flying, self._busy = [], {}, set()
            self._first_cursor = None
            for ticket in self._tickets.values():
                for info_hash in ticket.waiting:
                    ticket.results[info_hash] = None
                ticket.waiting = set()


def write_check(conn, info_hash, kind, trial, clean, spread=None):
    """One check into swarm.checks and swarm.health, in one transaction.
    Answers the stored numbers, or None when the torrent is gone."""
    state = verdict.state_of(clean)
    conn.script("BEGIN")
    try:
        before = conn.query("SELECT state, step, misses FROM swarm.health WHERE info_hash = decode($1, 'hex')",
                            (info_hash,)).one()
        step, misses, wait = (verdict.follow_up(state, before, spread) if spread
                              else verdict.follow_up(state, before))
        made = conn.query(
            "INSERT INTO swarm.checks (info_hash, at, kind, trial, state, seeds, connected, tried, refused,"
            " peers_found, dht_seeds, dht_peers, best_have, union_have, pieces, took_ms, claim_seeders,"
            " claim_leechers, claim_age_s, prev_state, prev_age_s, torrent_age_s)"
            " SELECT t.info_hash, now(), $2::smallint, $3::int, $4::smallint, $5::smallint, $6::smallint,"
            " $7::smallint, $8::smallint, $9::smallint, $10::int, $11::int, $12::real, $13::real, $14::int,"
            " $15::int, c.seeders, c.leechers, extract(epoch from now() - c.at)::int, h.state,"
            " extract(epoch from now() - h.checked_at)::int, extract(epoch from now() - t.created_at)::int"
            " FROM torrents t"
            " LEFT JOIN swarm.health h ON h.info_hash = t.info_hash"
            " LEFT JOIN LATERAL (SELECT max(s.seeders) AS seeders, max(s.leechers) AS leechers,"
            " max(s.updated_at) AS at FROM torrents_torrent_sources s WHERE s.info_hash = t.info_hash) c ON true"
            " WHERE t.info_hash = decode($1, 'hex')"
            " RETURNING claim_seeders, claim_leechers, prev_state",
            (info_hash, kind, trial, state, min(clean["seeds"], 30000), min(clean["connected"], 30000),
             min(clean["tried"], 30000), min(clean["refused"], 30000), min(clean["peers_found"], 30000),
             clean["dht_seeds"], clean["dht_peers"], clean["best_have"], clean["union_have"],
             clean["pieces"], clean["took_ms"])).one()
        if made is None:                                  # bitmagnet deleted the torrent meanwhile
            conn.script("ROLLBACK")
            return None
        conn.query(
            "INSERT INTO swarm.health (info_hash, state, checked_at, first_checked_at, checks, misses, step,"
            " seeded_at, seeds, connected, peers_found, best_have, union_have, next_check_at)"
            " VALUES (decode($1, 'hex'), $2::smallint, now(), now(), 1, $3::smallint, $4::smallint,"
            " CASE WHEN $2::smallint = 1 THEN now() END, $5::smallint, $6::smallint, $7::smallint, $8::real,"
            " $9::real, now() + make_interval(secs => $10::float8))"
            " ON CONFLICT (info_hash) DO UPDATE SET state = excluded.state, checked_at = excluded.checked_at,"
            " checks = swarm.health.checks + 1, misses = excluded.misses, step = excluded.step,"
            " seeded_at = coalesce(excluded.seeded_at, swarm.health.seeded_at), seeds = excluded.seeds,"
            " connected = excluded.connected, peers_found = excluded.peers_found,"
            " best_have = excluded.best_have, union_have = excluded.union_have,"
            " next_check_at = excluded.next_check_at",
            (info_hash, state, misses, step, min(clean["seeds"], 30000), min(clean["connected"], 30000),
             min(clean["peers_found"], 30000), clean["best_have"], clean["union_have"], wait))
        conn.script("COMMIT")
    except pg.PgError:
        conn.script("ROLLBACK")
        raise
    return {"state": state, "seeds": clean["seeds"], "connected": clean["connected"],
            "tried": clean["tried"], "peers_found": clean["peers_found"], "best_have": clean["best_have"],
            "union_have": clean["union_have"], "claim_seeders": made[0], "claim_leechers": made[1],
            "prev_state": made[2], "misses": misses, "took_ms": clean["took_ms"]}
