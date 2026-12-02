# rooms/swarm/app/index/search.py — the search of the index, with what the
# quality control knows about every result beside it.
#
# The words are looked up in the search column bitmagnet keeps for every
# torrent (torrent_contents.tsv). bitmagnet fills it with lower-case words
# of letters and digits, accents taken off; words() makes the same of what
# was typed, and every word must be found. What was typed never becomes
# part of a statement: the words travel as one value, and only letters and
# digits are ever in it. A full hash (40 hex characters) finds that one
# torrent. A search with no word bitmagnet could have kept (other
# alphabets, which bitmagnet writes down in Latin letters by a table this
# room does not have) looks through the names themselves instead, which is
# slower.
#
# Three orders:
#   quality    what the room would hand out: torrents with a seed seen
#              first (more seeds first), then the ones nobody checked yet
#              (by the index's own claim), then the ones without a seed
#   claim      by the seeders number the index itself holds: what a
#              program would pick that believes the index
#   relevance  by how well the words match, as bitmagnet orders its own
#              search
# Comparing `claim` with what a check then finds is the room's whole point.

import re
import unicodedata

MAX_WORDS = 12
MAX_WORD = 64
MAX_QUERY = 200
ORDERS = ("quality", "claim", "relevance")
HASH = re.compile(r"[0-9a-fA-F]{40}")

_COLUMNS = """
SELECT encode(t.info_hash, 'hex'), t.name, t.size, tc.content_type, coalesce(t.files_count, 1),
       extract(epoch from t.created_at)::bigint, tc.seeders, tc.leechers,
       h.state, extract(epoch from h.checked_at)::bigint, h.seeds, h.connected, h.peers_found, h.misses,
       extract(epoch from h.seeded_at)::bigint, h.best_have, h.union_have
"""
_WORDS = _COLUMNS + """
FROM torrent_contents tc
JOIN torrents t ON t.info_hash = tc.info_hash
LEFT JOIN swarm.health h ON h.info_hash = tc.info_hash
WHERE tc.tsv @@ $1::tsquery
"""
_BY = {
    "quality": " ORDER BY CASE WHEN h.state = 1 THEN 0 WHEN h.state IS NULL THEN 1 ELSE h.state END,"
               " coalesce(h.seeds, 0) DESC, coalesce(tc.seeders, -1) DESC,"
               " ts_rank_cd(tc.tsv, $1::tsquery) DESC LIMIT $2::int",
    "claim": " ORDER BY coalesce(tc.seeders, -1) DESC, ts_rank_cd(tc.tsv, $1::tsquery) DESC LIMIT $2::int",
    "relevance": " ORDER BY ts_rank_cd(tc.tsv, $1::tsquery) DESC LIMIT $2::int",
}
_NAMES = _COLUMNS + """
FROM torrents t
LEFT JOIN torrent_contents tc ON tc.info_hash = t.info_hash
LEFT JOIN swarm.health h ON h.info_hash = t.info_hash
WHERE t.name ILIKE '%' || $1 || '%' ESCAPE '!'
ORDER BY coalesce(tc.seeders, -1) DESC LIMIT $2::int
"""
_ONE = _COLUMNS + """
FROM torrents t
LEFT JOIN torrent_contents tc ON tc.info_hash = t.info_hash
LEFT JOIN swarm.health h ON h.info_hash = t.info_hash
WHERE t.info_hash = decode($1, 'hex') LIMIT $2::int
"""


def words(text):
    """The words of what was typed as bitmagnet keeps words: lower-case
    runs of ASCII letters and digits, accents taken off."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", text[:MAX_QUERY])
                    if not unicodedata.combining(char)).lower()
    found = []
    for word in re.findall(r"[a-z0-9]+", plain):
        if len(word) <= MAX_WORD and word not in found:
            found.append(word)
    return found[:MAX_WORDS]


def tsquery(found):
    """The words as the search column's question: all of them must be there."""
    return " & ".join(found)


def like_text(text):
    """What was typed, with the three signs LIKE reads made plain."""
    return text[:MAX_QUERY].replace("!", "!!").replace("%", "!%").replace("_", "!_")


def _row(row):
    (info_hash, name, size, kind, files, found, seeders, leechers, state, checked, seeds, connected,
     peers_found, misses, seeded, best, union) = row
    result = {"h": info_hash, "name": name, "size": size, "type": kind or "", "files": files, "found": found,
              "claim": {"seeders": seeders, "leechers": leechers}, "check": None}
    if state is not None:
        result["check"] = {"state": state, "at": checked, "seeds": seeds, "connected": connected,
                           "peers_found": peers_found, "misses": misses, "seeded_at": seeded,
                           "best_have": best, "union_have": union}
    return result


def search(conn, text, order="quality", limit=25):
    """Up to `limit` results for what was typed; ("", []) for nothing to look for."""
    limit = max(1, min(int(limit), 100))
    text = text.strip()
    if HASH.fullmatch(text):
        rows, how = conn.query(_ONE, (text.lower(), limit)).rows, "hash"
    else:
        found = words(text)
        if found:
            rows = conn.query(_WORDS + _BY[order if order in _BY else "quality"], (tsquery(found), limit * 2)).rows
            how = "words"
        elif text:
            rows, how = conn.query(_NAMES, (like_text(text), limit * 2)).rows, "names"
        else:
            return "", []
    seen, results = set(), []
    for row in rows:                                    # a torrent can have more than one content row
        if row[0] not in seen:
            seen.add(row[0])
            results.append(_row(row))
    return how, results[:limit]
