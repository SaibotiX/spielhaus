# rooms/world/app/language/levels.py — the two small tables that add what the
# StarDict files lack: jmdict-pos.dat (the part of speech of every sense, for
# JMdict builds without the part-of-speech lines) and word-levels.dat (how
# common a word is, and its JLPT level). Carries over the sections "Hashes
# shared by the side tables", "Part-of-speech table" and "Word levels" of
# yomu/lexicon.lua of the Yomu plugin; the tables are built by that
# plugin's scripts/build-jmdict-pos.lua and scripts/build-word-levels.js.
#
# Both tables are memory-mapped and searched in place. Unlike the Lua there
# is no table bundled with the code (open() needs a path), and a table that
# is missing or damaged raises TableError instead of being answered with nil.

import mmap
import os
import struct

_POS_MAGIC = b"YOMUPOS1"
_LEVELS_MAGIC = b"YOMULVL1"
_POS_HEADER = len(_POS_MAGIC) + 5 * 4
_RECORD = 12
_PAIR = struct.Struct("<II")
_ONE = struct.Struct("<I")


class TableError(Exception):
    """A .dat table that is missing, of another kind or damaged."""


def hash(s):
    """Two 32-bit hashes (FNV-1a and djb2) of a string's UTF-8 bytes, as unsigned numbers."""
    h1, h2 = 0x811C9DC5, 5381
    for byte in s.encode("utf-8", "surrogatepass"):
        h1 = ((h1 ^ byte) * 16777619) & 0xFFFFFFFF
        h2 = (h2 * 33 + byte) & 0xFFFFFFFF
    return h1, h2


def _map_table(path, magic, what):
    name = os.path.basename(path)
    try:
        with open(path, "rb") as handle:
            if os.fstat(handle.fileno()).st_size < len(magic) + 4:
                raise TableError("not a %s: %s" % (what, name))
            view = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
    except FileNotFoundError:
        raise TableError("missing " + name) from None
    except (OSError, ValueError) as error:
        raise TableError("%s cannot be read (%s)" % (name, type(error).__name__)) from None
    if view[:len(magic)] != magic:
        view.close()
        raise TableError("not a %s: %s" % (what, name))
    return view


def _find_record(view, base, count, key):
    """Where the record of a key starts among `count` records sorted by their
    two hashes, or -1."""
    h1, h2 = hash(key)
    unpack = _PAIR.unpack_from
    lo, hi = 0, count - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        at = base + mid * _RECORD
        m1, m2 = unpack(view, at)
        if m1 == h1 and m2 == h2:
            return at
        if m1 < h1 or (m1 == h1 and m2 < h2):
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


class PosTable:
    """The part-of-speech table.

    An entry is found by a hash of its spellings, readings, number of senses
    and first meaning (key A), or of its spellings and readings alone (key B,
    stored only where that names one entry), so the table keeps working for
    most entries of a slightly newer JMdict.

    Layout (little-endian uint32): "YOMUPOS1", n_names, names_len, n_patterns,
    pattern_blob_len, n_records, names (joined by a line feed), pattern
    offsets (n_patterns + 1), pattern blob, records (h1, h2, pattern) sorted
    by h1, h2. A pattern is one byte per name (index + 1), with 0 between
    senses.
    """

    __slots__ = ("names", "n", "_view", "_patterns", "_offsets_at", "_blob_at", "_blob_len",
                 "_records_at", "_damaged")

    def __init__(self, view, name):
        self._view = view
        self._damaged = "damaged part-of-speech table: " + name
        if len(view) < _POS_HEADER:
            raise TableError("not a part-of-speech table: " + name)
        n_names, names_len, n_patterns, blob_len, n_records = struct.unpack_from(
            "<5I", view, len(_POS_MAGIC))
        offsets_at = _POS_HEADER + names_len
        blob_at = offsets_at + (n_patterns + 1) * 4
        records_at = blob_at + blob_len
        records_at += (4 - records_at % 4) % 4
        if records_at + n_records * _RECORD != len(view):
            raise TableError(self._damaged)
        names = [raw.decode("utf-8", "replace")
                 for raw in view[_POS_HEADER:offsets_at].split(b"\n") if raw]
        if len(names) != n_names:
            raise TableError(self._damaged)
        self.names = names
        self.n = n_records
        self._patterns = n_patterns
        self._offsets_at = offsets_at
        self._blob_at = blob_at
        self._blob_len = blob_len
        self._records_at = records_at

    @classmethod
    def open(cls, path):
        """The table in the file at `path`; TableError when there is none."""
        view = _map_table(path, _POS_MAGIC, "part-of-speech table")
        try:
            return cls(view, os.path.basename(path))
        except TableError:
            view.close()
            raise

    def close(self):
        self._view.close()

    @staticmethod
    def keys(e):
        """Lookup keys of a parsed entry: A (with the first meaning) and B (without)."""
        hr = "|".join(e.heads) + "\t" + "|".join(e.readings)
        first = (e.senses[0].gloss if e.senses else None) or ""
        return "%s\t%d\t%s" % (hr, len(e.senses), first), hr

    def pattern(self, number):
        """The part-of-speech names of pattern `number`, sense by sense."""
        if not 0 <= number < self._patterns:
            raise TableError(self._damaged)
        start, end = _PAIR.unpack_from(self._view, self._offsets_at + number * 4)
        if not start <= end <= self._blob_len:
            raise TableError(self._damaged)
        senses = [[]]
        for code in self._view[self._blob_at + start:self._blob_at + end]:
            if code == 0:
                senses.append([])
            elif code > len(self.names):
                raise TableError(self._damaged)
            else:
                senses[-1].append(self.names[code - 1])
        return senses

    def find(self, key):
        at = _find_record(self._view, self._records_at, self.n, key)
        if at < 0:
            return None
        return self.pattern(_ONE.unpack_from(self._view, at + 8)[0])

    def lookup(self, e):
        """Part-of-speech names per sense ([["Ichidan verb", "Transitive verb"],
        …]) of a parsed entry, or None."""
        a, b = PosTable.keys(e)
        return self.find(a) or self.find(b)


class Levels:
    """The word levels.

    Layout (little-endian): "YOMULVL1", uint32 record count, then 12-byte
    records sorted by (h1, h2): the two hashes of a key ("spelling<TAB>reading"
    for one way of writing a word, "=first spelling<TAB>reading" for the word
    as a whole; the spelling is empty for words without kanji), uint8 rank,
    uint8 jlpt, uint16 0.
    """

    __slots__ = ("n", "_view")

    def __init__(self, view, name):
        self._view = view
        self.n = _ONE.unpack_from(view, len(_LEVELS_MAGIC))[0]
        if 12 + self.n * _RECORD != len(view):
            raise TableError("damaged word level table: " + name)

    @classmethod
    def open(cls, path):
        """The table in the file at `path`; TableError when there is none."""
        view = _map_table(path, _LEVELS_MAGIC, "word level table")
        try:
            return cls(view, os.path.basename(path))
        except TableError:
            view.close()
            raise

    def close(self):
        self._view.close()

    def get(self, key):
        """(rank, JLPT level) for a key, None if absent: rank 1 (most common)
        … 60 or 0 for unknown, level 5 … 1 or 0 for none."""
        at = _find_record(self._view, 12, self.n, key)
        if at < 0:
            return None
        return self._view[at + 8], self._view[at + 9]
