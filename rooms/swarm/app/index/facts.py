# rooms/swarm/app/index/facts.py — how large the index is: one question to
# the database, answered as plain numbers for the recorder and the cap.
#
#   db_bytes     everything the index's database takes on disk
#   wal_bytes    the database server's own journal, which grows and shrinks
#                with the writing (it counts towards the cap: it is disk the
#                index takes)
#   db_*         the server's counters for this database since its last
#                reset: transactions, rows written, blocks read from disk
#                and found in memory, bytes of temporary files
#   n_*          how many rows the tables hold, as the server estimates
#                them (counting a million rows every few seconds would be
#                a load of its own)
#   sz_*         what the largest tables take with their indexes
# Table names are fixed in this file; nothing of a request reaches a
# statement here.

SIZES = ("torrents", "torrent_files", "torrent_contents", "torrents_torrent_sources", "queue_jobs")

_FACTS = """
SELECT pg_database_size(current_database()),
       (SELECT coalesce(sum(size), 0)::bigint FROM pg_ls_waldir()),
       (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()),
       d.xact_commit, d.tup_inserted, d.tup_updated, d.tup_deleted, d.blks_read, d.blks_hit, d.temp_bytes,
       d.deadlocks
FROM pg_stat_database d WHERE d.datname = current_database()
"""
_ROWS = """
SELECT schemaname || '.' || relname, n_live_tup, pg_total_relation_size(relid)
FROM pg_stat_user_tables WHERE schemaname IN ('public', 'swarm')
"""


def read(conn):
    """The index's numbers now."""
    found = {}
    row = conn.query(_FACTS).one()
    if row is not None:
        names = ("db_bytes", "wal_bytes", "db_conns", "db_xact", "db_tup_ins", "db_tup_upd", "db_tup_del",
                 "db_blks_read", "db_blks_hit", "db_temp_bytes", "db_deadlocks")
        found.update({name: int(value) for name, value in zip(names, row) if value is not None})
    for name, rows, size in conn.query(_ROWS).rows:
        schema, _, table = name.partition(".")
        short = table if schema == "public" else "swarm_" + table
        if schema == "swarm" or table in SIZES:
            found["n_" + short] = int(rows or 0)
            found["sz_" + short] = int(size or 0)
    return found


def exact_counts(conn):
    """The true row counts (slow on a full index; for a generation's last look)."""
    return {
        "torrents": conn.query("SELECT count(*) FROM torrents").value(0),
        "files": conn.query("SELECT count(*) FROM torrent_files").value(0),
    }
