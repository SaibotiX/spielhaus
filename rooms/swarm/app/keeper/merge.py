# rooms/swarm/app/keeper/merge.py — puts an archived generation back into
# the living index, when the disk has room for it again.
#
# For every torrent of the archive that the index does not hold yet it
# writes what bitmagnet's crawler would have written (the torrent, its
# files, the DHT's old claim with its old date) and queues the torrent for
# bitmagnet's classifier, which then makes the search columns as it does
# for a torrent it found itself. A torrent the index already holds is left
# as it is. The room's old verdicts are not put back: they were true then.
#
# It is the one place where the room writes into bitmagnet's tables, and it
# writes only rows of the shapes below. The queue's row is the one
# bitmagnet writes for itself in the pinned version: queue
# `process_torrent`, the hashes as JSON, and as its fingerprint the SHA-256
# of the queue's name and that JSON.

import hashlib
import json
import lzma

BATCH = 200
QUEUE = "process_torrent"

_TORRENTS = """
INSERT INTO torrents (info_hash, name, size, private, files_status, files_count, created_at, updated_at)
SELECT decode(r.h, 'hex'), r.n, r.s, coalesce(r.p, false), r.fs::"FilesStatus", r.fc, to_timestamp(r.c), now()
FROM json_to_recordset($1::json) AS r(h text, n text, s bigint, p boolean, fs text, fc integer, c bigint)
ON CONFLICT (info_hash) DO NOTHING
RETURNING encode(info_hash, 'hex')
"""
_FILES = """
INSERT INTO torrent_files (info_hash, index, path, size, created_at, updated_at)
SELECT decode(r.h, 'hex'), r.i, r.p, r.s, now(), now()
FROM json_to_recordset($1::json) AS r(h text, i integer, p text, s bigint)
ON CONFLICT DO NOTHING
"""
_SOURCES = """
INSERT INTO torrents_torrent_sources (source, info_hash, seeders, leechers, created_at, updated_at)
SELECT 'dht', decode(r.h, 'hex'), r.se, r.le, now(), to_timestamp(coalesce(r.at, 0))
FROM json_to_recordset($1::json) AS r(h text, se integer, le integer, at bigint)
ON CONFLICT DO NOTHING
"""
_JOB = """
INSERT INTO queue_jobs (fingerprint, queue, status, payload, max_retries, run_after, archival_duration,
                        created_at, priority)
VALUES ($1, 'process_torrent', 'pending', $2::jsonb, 2, now(), interval '168 hours', now(), 10)
ON CONFLICT DO NOTHING
"""


def job_of(hashes):
    """(fingerprint, payload) of the classifier's job for these hashes, as bitmagnet writes it."""
    payload = json.dumps({"InfoHashes": list(hashes)}, separators=(",", ":"))
    return hashlib.sha256((QUEUE + payload).encode("ascii")).hexdigest(), payload


def clean_line(line):
    """One archive line as the statements above want it, or None for a line
    that is no torrent (the header, a damaged line)."""
    if not isinstance(line, dict):
        return None
    info_hash, name, size = line.get("h"), line.get("n"), line.get("s")
    if (not isinstance(info_hash, str) or len(info_hash) != 40
            or any(char not in "0123456789abcdef" for char in info_hash)
            or not isinstance(name, str) or "\x00" in name
            or not isinstance(size, int) or isinstance(size, bool) or size < 0):
        return None
    status = line.get("fs") if line.get("fs") in ("no_info", "single", "multi", "over_threshold") else "no_info"
    found = line.get("c") if isinstance(line.get("c"), int) else 0
    count = line.get("fc") if isinstance(line.get("fc"), int) and not isinstance(line.get("fc"), bool) else None
    files = []
    for index, item in enumerate(line.get("f") or ()):
        if (isinstance(item, list) and len(item) == 2 and isinstance(item[0], str) and "\x00" not in item[0]
                and isinstance(item[1], int) and not isinstance(item[1], bool) and item[1] >= 0):
            files.append({"h": info_hash, "i": index, "p": item[0], "s": item[1]})
    source = line.get("src")
    claim = None
    if isinstance(source, list) and len(source) == 3:
        seeders, leechers, at = (value if isinstance(value, int) and not isinstance(value, bool) else None
                                 for value in source)
        claim = {"h": info_hash, "se": seeders, "le": leechers, "at": at}
    return ({"h": info_hash, "n": name, "s": size, "p": bool(line.get("p")), "fs": status, "fc": count,
             "c": found}, files, claim or {"h": info_hash, "se": None, "le": None, "at": found})


def merge(conn, path, limit=None):
    """Merge the torrents file at `path` into the database behind `conn`.
    Answers {"read", "new", "files", "jobs"}."""
    counts = {"read": 0, "new": 0, "files": 0, "jobs": 0}
    batch = []

    def flush():
        if not batch:
            return
        fresh = {row[0] for row in conn.query(_TORRENTS, (json.dumps([item[0] for item in batch]),)).rows}
        if fresh:
            files = [entry for item in batch if item[0]["h"] in fresh for entry in item[1]]
            if files:
                counts["files"] += conn.query(_FILES, (json.dumps(files),)).count()
            conn.query(_SOURCES, (json.dumps([item[2] for item in batch if item[0]["h"] in fresh]),))
            fingerprint, payload = job_of(sorted(fresh))
            counts["jobs"] += conn.query(_JOB, (fingerprint, payload)).count()
            counts["new"] += len(fresh)
        batch.clear()

    with lzma.open(path, "rt", encoding="utf-8", errors="replace") as packed:
        for text in packed:
            if limit is not None and counts["read"] >= limit:
                break
            try:
                clean = clean_line(json.loads(text))
            except ValueError:
                clean = None
            if clean is None:
                continue
            counts["read"] += 1
            batch.append(clean)
            if len(batch) >= BATCH:
                flush()
    flush()
    return counts
