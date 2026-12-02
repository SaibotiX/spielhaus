# rooms/swarm/app/db/schema.py — the room's own tables in the index's
# database, in a schema of their own (`swarm`), beside bitmagnet's tables,
# which the room only ever reads.
#
#   swarm.health   one row per torrent that was checked: what the last check
#                  saw and when the next one is due. It goes with the
#                  torrent when bitmagnet deletes it.
#   swarm.checks   every check as one row, never changed afterwards: what
#                  was seen, what the index claimed at that moment and what
#                  the room had said before. Every number about the index's
#                  quality is counted from this table.
#
# A state is a small number (STATES below); a kind says why a check ran
# (KINDS). The tables are made once bitmagnet has made its own (health
# points at its `torrents`); every statement can run again without harm.
# The whole database, these tables with it, ends with its generation
# (keeper/cap.py): what is to be kept is written into the archive first.

SEEDED, PARTIAL, UNREACHABLE, SILENT = 1, 2, 3, 4
STATES = {SEEDED: "seeded", PARTIAL: "partial", UNREACHABLE: "unreachable", SILENT: "silent"}
STATE_NUMBERS = {name: number for number, name in STATES.items()}

FIRST, RECHECK, AUDIT, ASK, TRIAL = 0, 1, 2, 3, 4
KINDS = {FIRST: "first", RECHECK: "recheck", AUDIT: "audit", ASK: "ask", TRIAL: "trial"}

DDL = """
CREATE SCHEMA IF NOT EXISTS swarm;
CREATE TABLE IF NOT EXISTS swarm.health (
  info_hash bytea PRIMARY KEY REFERENCES public.torrents (info_hash) ON DELETE CASCADE,
  state smallint NOT NULL,
  checked_at timestamptz NOT NULL,
  first_checked_at timestamptz NOT NULL,
  checks integer NOT NULL DEFAULT 1,
  misses smallint NOT NULL DEFAULT 0,
  step smallint NOT NULL DEFAULT 0,
  seeded_at timestamptz,
  seeds smallint NOT NULL DEFAULT 0,
  connected smallint NOT NULL DEFAULT 0,
  peers_found smallint NOT NULL DEFAULT 0,
  best_have real,
  union_have real,
  next_check_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS health_next_check_idx ON swarm.health (next_check_at);
CREATE TABLE IF NOT EXISTS swarm.checks (
  id bigserial PRIMARY KEY,
  info_hash bytea NOT NULL,
  at timestamptz NOT NULL,
  kind smallint NOT NULL,
  trial integer,
  state smallint NOT NULL,
  seeds smallint NOT NULL,
  connected smallint NOT NULL,
  tried smallint NOT NULL,
  refused smallint NOT NULL,
  peers_found smallint NOT NULL,
  dht_seeds integer,
  dht_peers integer,
  best_have real,
  union_have real,
  pieces integer,
  took_ms integer NOT NULL,
  claim_seeders integer,
  claim_leechers integer,
  claim_age_s integer,
  prev_state smallint,
  prev_age_s integer,
  torrent_age_s integer
);
CREATE INDEX IF NOT EXISTS checks_at_idx ON swarm.checks (at);
CREATE INDEX IF NOT EXISTS checks_trial_idx ON swarm.checks (trial) WHERE trial IS NOT NULL;
"""


def index_ready(conn):
    """True once bitmagnet has made its tables in this database."""
    return conn.query("SELECT to_regclass('public.torrents') IS NOT NULL"
                      " AND to_regclass('public.torrent_contents') IS NOT NULL").value(False)


def ensure(conn):
    """Make the room's tables; False while bitmagnet's are not there yet."""
    if not index_ready(conn):
        return False
    conn.script(DDL)
    return True


# The columns of bitmagnet's tables that the room reads. A pinned bitmagnet
# that named one differently would make every query fail with a message
# nobody understands, so the room asks once and says which column is gone.
READS = {
    "torrents": ("info_hash", "name", "size", "files_status", "files_count", "created_at"),
    "torrent_files": ("info_hash", "index", "path", "size"),
    "torrent_contents": ("info_hash", "content_type", "tsv", "seeders", "leechers"),
    "torrents_torrent_sources": ("info_hash", "source", "seeders", "leechers", "updated_at"),
    "queue_jobs": ("status",),
}


def missing_columns(conn):
    """["table.column", ...] of READS that this database does not have."""
    have = {(table, column) for table, column in conn.query(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'public'").rows}
    return sorted("%s.%s" % (table, column) for table, columns in READS.items()
                  for column in columns if (table, column) not in have)
