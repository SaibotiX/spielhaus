# rooms/swarm/app/keeper/archive.py — writes a generation of the index into
# a small archive before its database is given up, and keeps the folder of
# archives within its own budget.
#
# What is kept is what cannot be had again: what came from the network and
# what the room saw. For every torrent one line of JSON: its hash, name and
# size, when it was found, its files (as far as bitmagnet kept them), what
# the DHT said about its seeds at the time, the kind of content bitmagnet
# took it for, and the room's last verdict. In a second file every check
# the room ever made in that generation. What is left out is everything a
# later bitmagnet can make again from these lines: the search columns, the
# indexes, the classifier's tables. That is why an archive is a small part
# of the database it came from; merge.py puts one back.
#
# Three files per generation in the archive folder:
#   gen-0003.torrents.jsonl.xz   the torrents (first line: a header)
#   gen-0003.checks.jsonl.xz     the checks (first line: the column names)
#   gen-0003.json                what the two hold: counts, sizes, SHA-256
# Each data file is written beside itself (`.part`) and renamed when
# complete; the .json is written last, so a generation without a .json was
# never finished and is removed at the next run. verify() reads a finished
# file back from disk and counts its lines: only a file that passes is
# counted as an archive, and only then is its database given up.

import hashlib
import json
import lzma
import os
import re

NAME = re.compile(r"gen-(\d{4,})\.json")
PRESET = 6
CHECK_COLUMNS = ("info_hash", "at", "kind", "trial", "state", "seeds", "connected", "tried", "refused",
                 "peers_found", "dht_seeds", "dht_peers", "best_have", "union_have", "pieces", "took_ms",
                 "claim_seeders", "claim_leechers", "claim_age_s", "prev_state", "prev_age_s", "torrent_age_s")

_TORRENTS = """
SELECT encode(t.info_hash, 'hex'), t.name, t.size, extract(epoch from t.created_at)::bigint,
       t.files_status::text, t.files_count, t.private,
       (SELECT json_agg(json_build_array(f.path, f.size) ORDER BY f.index)
          FROM torrent_files f WHERE f.info_hash = t.info_hash),
       (SELECT json_build_array(max(s.seeders), max(s.leechers), extract(epoch from max(s.updated_at))::bigint)
          FROM torrents_torrent_sources s WHERE s.info_hash = t.info_hash),
       (SELECT c.content_type FROM torrent_contents c WHERE c.info_hash = t.info_hash LIMIT 1),
       h.state, extract(epoch from h.checked_at)::bigint, extract(epoch from h.seeded_at)::bigint,
       h.checks, h.misses
FROM torrents t LEFT JOIN swarm.health h ON h.info_hash = t.info_hash
"""
_CHECKS = """
SELECT encode(info_hash, 'hex'), extract(epoch from at)::bigint, kind, trial, state, seeds, connected, tried,
       refused, peers_found, dht_seeds, dht_peers, best_have, union_have, pieces, took_ms, claim_seeders,
       claim_leechers, claim_age_s, prev_state, prev_age_s, torrent_age_s
FROM swarm.checks ORDER BY id
"""


class ArchiveError(Exception):
    """An archive could not be written or did not read back as written."""


class _Hashing:
    """A file that hashes what is written through it."""

    def __init__(self, handle):
        self._handle = handle
        self.digest = hashlib.sha256()
        self.size = 0

    def write(self, data):
        self.digest.update(data)
        self.size += len(data)
        return self._handle.write(data)

    def flush(self):
        self._handle.flush()


def paths(folder, generation):
    stem = os.path.join(folder, "gen-%04d" % generation)
    return stem + ".torrents.jsonl.xz", stem + ".checks.jsonl.xz", stem + ".json"


def _dump(rows, header, path):
    """Write `header` and one line per row; answers (lines, bytes, sha256)."""
    part = path + ".part"
    lines = 0
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "wb") as raw:
        hashing = _Hashing(raw)
        with lzma.LZMAFile(hashing, "w", preset=PRESET) as packed:
            packed.write(json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
            for row in rows:
                packed.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
                lines += 1
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(part, path)
    return lines, hashing.size, hashing.digest.hexdigest()


def _torrent_line(row):
    (info_hash, name, size, found, files_status, files_count, private, files, source, kind,
     state, checked, seeded, checks, misses) = row
    line = {"h": info_hash, "n": name, "s": size, "c": found, "fs": files_status}
    if files_count is not None:
        line["fc"] = files_count
    if private:
        line["p"] = True
    if files:
        line["f"] = files
    if source and source != [None, None, None]:
        line["src"] = source
    if kind:
        line["ct"] = kind
    if state is not None:
        line["q"] = [state, checked, seeded, checks, misses]
    return line


def verify(path):
    """Read a finished file back: (lines after the first, bytes on disk, sha256)."""
    digest, size, lines = hashlib.sha256(), 0, -1
    try:
        with open(path, "rb") as raw:
            for block in iter(lambda: raw.read(1 << 20), b""):
                digest.update(block)
                size += len(block)
        with lzma.open(path, "rb") as packed:
            for _line in packed:
                lines += 1
    except (OSError, lzma.LZMAError, EOFError):
        raise ArchiveError("unreadable")
    if lines < 0:
        raise ArchiveError("empty")
    return lines, size, digest.hexdigest()


def export(conn, folder, generation, about):
    """Write generation `generation` of the database behind `conn` into
    `folder`; `about` (numbers and short words) goes into its .json.
    Answers what the .json holds. Raises ArchiveError when a file does not
    read back as it was written."""
    torrents_path, checks_path, meta_path = paths(folder, generation)
    header = {"swarm_archive": 1, "generation": generation, "what": "torrents",
              "keys": {"h": "info hash", "n": "name", "s": "size", "c": "found (unix time)",
                       "fs": "files status", "fc": "files count", "p": "private", "f": "files [path, size]",
                       "src": "DHT claim [seeders, leechers, unix time]", "ct": "content type",
                       "q": "last verdict [state, checked, last seeded, checks, misses]"}}
    written = _dump((_torrent_line(row) for row in conn.stream(_TORRENTS, batch=1000)), header, torrents_path)
    checks = _dump(conn.stream(_CHECKS, batch=5000),
                   {"swarm_archive": 1, "generation": generation, "what": "checks", "columns": CHECK_COLUMNS},
                   checks_path)
    for path, (lines, size, digest) in ((torrents_path, written), (checks_path, checks)):
        if verify(path) != (lines, size, digest):
            raise ArchiveError("differs")
    meta = dict(about)
    meta.update({"swarm_archive": 1, "generation": generation,
                 "torrents": written[0], "torrents_bytes": written[1], "torrents_sha256": written[2],
                 "checks": checks[0], "checks_bytes": checks[1], "checks_sha256": checks[2]})
    part = meta_path + ".part"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w",
              encoding="ascii") as handle:
        json.dump(meta, handle, ensure_ascii=True, sort_keys=True, indent=1)
        handle.write("\n")
    os.replace(part, meta_path)
    return meta


def listing(folder):
    """What the folder's finished archives say about themselves, oldest first."""
    found = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        match = NAME.fullmatch(name)
        if not match:
            continue
        try:
            with open(os.path.join(folder, name), encoding="ascii") as handle:
                meta = json.loads(handle.read(65536))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and meta.get("generation") == int(match.group(1)):
            found.append(meta)
    return sorted(found, key=lambda meta: meta["generation"])


def size_of(meta):
    return int(meta.get("torrents_bytes", 0)) + int(meta.get("checks_bytes", 0))


def remove(folder, generation):
    for path in paths(folder, generation):
        for name in (path, path + ".part"):
            try:
                os.unlink(name)
            except OSError:
                pass


def tidy(folder):
    """Remove what an unfinished run left: parts, and data files without a .json."""
    finished = {meta["generation"] for meta in listing(folder)}
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        match = re.fullmatch(r"gen-(\d{4,})\.(?:torrents|checks)\.jsonl\.xz(\.part)?|gen-(\d{4,})\.json\.part", name)
        if match and (match.group(2) or match.group(3) or int(match.group(1)) not in finished):
            try:
                os.unlink(os.path.join(folder, name))
            except OSError:
                pass


def prune(folder, budget):
    """Delete the oldest archives until the folder is within `budget` bytes;
    the newest always stays. Answers the generations deleted."""
    metas = listing(folder)
    total = sum(size_of(meta) for meta in metas)
    gone = []
    while len(metas) > 1 and total > budget:
        oldest = metas.pop(0)
        total -= size_of(oldest)
        remove(folder, oldest["generation"])
        gone.append(oldest["generation"])
    return gone
