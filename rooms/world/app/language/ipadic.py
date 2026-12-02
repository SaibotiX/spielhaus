# rooms/world/app/language/ipadic.py — the tokenizer's dictionary file, read
# in place. It is the Yomu plugin's data/ipadic.dat, built by
# its scripts/build-ipadic.js from the kuromoji.js IPADIC; this module carries
# over the part of yomu/tokenizer.lua that opens the file and reads its
# records, strings and tables.
# License: the double-array trie lookup and the unknown-word classes are
# ported from kuromoji.js, itself a port of kuromoji
# (https://github.com/atilika/kuromoji), via the Yomu plugin; both are in
# the README's Third-party table. Unlike the rest of the repository this
# file is under the Apache License 2.0; the licenses and notices of both
# projects are in this folder: LICENSE-kuromoji-js, NOTICE-kuromoji-js,
# LICENSE-kuromoji and NOTICE-kuromoji.
#
# File layout (little-endian, every section 4-byte aligned):
#   "YOMUDIC2", uint32 section count, then per section: uint32 offset, size
#    0 base, 1 check   int32[]  the double-array trie (kuromoji format)
#    2 tokens          20 bytes per entry: int16 left id, right id, cost,
#                      uint16 feature id, uint32 ruby, base and reading (each
#                      an offset into strings; 0: none, or same as the surface)
#    3 mapidx          int32[]  trie value -> offset into mapdata, -1 if none
#    4 mapdata         int32[]  count, entry number…
#    5 cc              int16[]  forward dim, backward dim, matrix[fwd][bwd]
#    6 strings         NUL-terminated UTF-8 (offset 0 is an empty string)
#    7 charcat         uint8[65536]  character class of every UCS-2 code point
#    8 classes         12 bytes per class: uint8 invoke, uint8 group, uint16 0,
#                      uint32 name, int32 offset into mapdata (unknown entries)
#    9 unk             unknown-word entries, laid out as tokens
#   10 features        uint32[]  per feature id the offset in strings of
#                      "pos,pos1,pos2,pos3,conjugation type,conjugation form"
#   11 xkeys           12 bytes per kana spelling, sorted by its bytes: uint32
#                      spelling, uint32 first entry in xtokens, uint32 count
#   12 xtokens         20 bytes per entry: int16 left id, right id, cost,
#                      uint16 feature id, uint32 base (in kana; 0: the
#                      spelling), uint32 the dictionary form with kanji, uint8
#                      rank, uint8 JLPT level, uint8 flags, uint8 0
# A ruby string is pieces separated by \x1f; a piece is plain text or
# "base\x1ereading".
#
# The file stays on disk: the trie, the connection costs and the records are
# read through views over the memory map, and only what a text needs becomes
# Python objects, in caches that empty themselves when they are full.

import mmap
import struct
import sys

from language.text import to_hiragana

MAGIC = b"YOMUDIC2"
RECORD = 20
_CACHE_LIMIT = 8192     # entries per cache
_HEADER = struct.Struct("<II")
_TOKEN = struct.Struct("<hhhHIII")
_SPELLING = struct.Struct("<hhhHIIBBBx")
_CLASS = struct.Struct("<BBxxIi")


class IpadicError(Exception):
    """The tokenizer dictionary is missing, is not a YOMUDIC2 file or is damaged."""


class Cache(dict):
    """A dict that forgets everything when it holds `limit` entries."""

    __slots__ = ("limit",)

    def __init__(self, limit=_CACHE_LIMIT):
        super().__init__()
        self.limit = limit

    def put(self, key, value):
        if len(self) >= self.limit:
            self.clear()
        self[key] = value
        return value


class CharClass:
    """A character class of the unknown-word rules: `invoke` (offer an unknown
    word even where the dictionary has words), `group` (take a whole run of
    the class as one word), and its unknown-word entries as lattice entries."""

    __slots__ = ("name", "invoke", "group", "unknown")

    def __init__(self, name, invoke, group, unknown):
        self.name = name
        self.invoke = invoke
        self.group = group
        self.unknown = unknown


class Feature:
    """Part of speech and conjugation of an entry (None where IPADIC has "*")."""

    __slots__ = ("pos", "pos1", "pos2", "pos3", "ctype", "cform")

    def __init__(self, parts):
        parts = [None if p == "*" else p for p in parts] + [None] * 6
        self.pos, self.pos1, self.pos2, self.pos3, self.ctype, self.cform = parts[:6]


class Piece:
    """One piece of a word's furigana: `text`, and `rt` (the reading printed
    above it) or None for kana that need none."""

    __slots__ = ("text", "rt")

    def __init__(self, text, rt=None):
        self.text = text
        self.rt = rt


class Ipadic:
    """The dictionary file, memory-mapped. close() gives the map back."""

    def __init__(self, path):
        if sys.byteorder != "little":
            raise IpadicError("the tokenizer dictionary is read in place, which needs a "
                              "little-endian machine")
        try:
            with open(path, "rb") as handle:
                self._map = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError) as error:      # ValueError: the file is empty
            raise IpadicError("cannot open the tokenizer dictionary %s: %s"
                              % (path, error)) from None
        self.path = path
        self._views = [memoryview(self._map)]
        self._damaged = "damaged tokenizer dictionary: " + path
        try:
            self._read(path)
        except IpadicError:
            self.close()
            raise
        except (struct.error, IndexError, ValueError) as error:
            # a table that points outside the file, a name that is no text
            self.close()
            raise IpadicError(self._damaged) from error

    def _read(self, path):
        data = self._map
        if len(data) < 12 or data[:8] != MAGIC:
            raise IpadicError("not a Yomu tokenizer dictionary (YOMUDIC2): " + path)
        count = struct.unpack_from("<I", data, 8)[0]
        if count < 11:
            raise IpadicError("incomplete tokenizer dictionary: " + path)
        if 12 + 8 * count > len(data):
            raise IpadicError("truncated tokenizer dictionary: " + path)
        sections = [_HEADER.unpack_from(data, 12 + 8 * k) for k in range(count)]
        if any(off + size > len(data) for off, size in sections):
            raise IpadicError("truncated tokenizer dictionary: " + path)
        self.base = self._view(sections[0], "i")
        self.check = self._view(sections[1], "i")
        self.trie_n = len(self.base)
        if len(self.check) != self.trie_n or self.trie_n == 0:
            raise IpadicError(self._damaged)
        self._tokens = sections[2][0]
        self.mapidx = self._view(sections[3], "i")
        self.mapidx_n = len(self.mapidx)
        self.mapdata = self._view(sections[4], "i")
        self.cc = self._view(sections[5], "h")
        if len(self.cc) < 2 or len(self.cc) < 2 + self.cc[0] * self.cc[1]:
            raise IpadicError(self._damaged)
        self.cc_bwd = self.cc[1]
        self._strings = sections[6][0]
        self.charcat = self._view(sections[7], "B")
        if len(self.charcat) < 0x10000:
            raise IpadicError(self._damaged)
        self._unk = sections[9][0]
        self._featoff = self._view(sections[10], "I")
        self._features = {}
        self._entries = Cache()
        self._infos = Cache()
        self._spellings = Cache()
        self.xkeys = self.xkeys_n = self._xtokens = None
        if count >= 13:
            self.xkeys = self._view(sections[11], "I")
            self.xkeys_n = len(self.xkeys) // 3
            self._xtokens = sections[12][0]
        self.classes = []
        self.default_class = 0
        off, size = sections[8]
        for number in range(size // 12):
            invoke, group, name, unknown = _CLASS.unpack_from(data, off + 12 * number)
            name = self.string(name)
            self.classes.append(CharClass(name, invoke == 1, group == 1,
                                          self._unknown_entries(unknown)))
            if name == "DEFAULT":
                self.default_class = number
        if not self.classes:
            raise IpadicError(self._damaged)

    def _view(self, section, fmt):
        """A typed view over one section of the map."""
        off, size = section
        if size % struct.calcsize(fmt):
            raise IpadicError(self._damaged)
        part = self._views[0][off:off + size]
        view = part.cast(fmt)
        self._views += [part, view]
        return view

    def close(self):
        """Gives the memory map back; the dictionary cannot be used afterwards."""
        for view in reversed(self._views):
            view.release()
        self._views = []
        self._map.close()

    def string(self, off):
        """The NUL-terminated string at an offset of the strings section."""
        start = self._strings + off
        return self._map[start:self._map.find(b"\0", start)].decode("utf-8")

    def _lattice_entry(self, number, record):
        """(entry number, left id, where its row of the cost matrix starts, cost)."""
        left, right, cost = struct.unpack_from("<hhh", self._map, record)
        return (number, left, 2 + right * self.cc_bwd, cost)

    def _unknown_entries(self, at):
        """The unknown-word entries listed at mapdata[at] (None when at < 0)."""
        if at < 0:
            return None
        numbers = self.mapdata[at + 1:at + 1 + self.mapdata[at]]
        return tuple(self._lattice_entry(n, self._unk + n * RECORD) for n in numbers)

    def entries(self, value):
        """The dictionary entries of a trie value, as lattice entries."""
        found = self._entries.get(value)
        if found is None:
            # the root reads as its own end, with the value -1: that is no word
            at = self.mapidx[value] if 0 <= value < self.mapidx_n else -1
            numbers = self.mapdata[at + 1:at + 1 + self.mapdata[at]] if at >= 0 else ()
            found = self._entries.put(value, tuple(
                self._lattice_entry(n, self._tokens + n * RECORD) for n in numbers))
        return found

    def lookup(self, surface):
        """The lattice entries of the word spelled exactly `surface` (an empty
        tuple when the dictionary has none)."""
        base, check, trie_n = self.base, self.check, self.trie_n
        if "\0" in surface:
            return ()       # no word holds a NUL: its byte is what ends a word in the trie
        parent = 0
        for byte in surface.encode("utf-8", "surrogatepass"):
            child = base[parent] + byte
            if child < 0 or child >= trie_n or check[child] != parent:
                return ()
            parent = child
        grand = base[parent]
        if grand < 0 or grand >= trie_n or check[grand] != parent or base[grand] > 0:
            return ()
        return self.entries(-base[grand] - 1)

    def feature(self, number):
        found = self._features.get(number)
        if found is None:
            found = Feature(self.string(self._featoff[number]).split(","))
            self._features[number] = found      # bounded: one per feature id of the file
        return found

    def unknown_feature(self, number):
        """The feature of an unknown-word entry."""
        return self.feature(struct.unpack_from("<H", self._map, self._unk + number * RECORD + 6)[0])

    def ruby_pieces(self, off):
        """The pieces of an encoded ruby string, as a tuple of Piece."""
        pieces = []
        for piece in self.string(off).split("\x1f"):
            base, mark, rt = piece.partition("\x1e")
            pieces.append(Piece(base, rt) if mark else Piece(piece))
        return tuple(pieces)

    def info(self, number):
        """(feature, dictionary form, furigana pieces, reading) of an entry.
        The form is None when it is the surface, the pieces are None when the
        word needs no furigana, the reading is None when it is the surface
        itself (a kana word)."""
        found = self._infos.get(number)
        if found is None:
            _, _, _, feature, ruby, base, reading = _TOKEN.unpack_from(
                self._map, self._tokens + number * RECORD)
            pieces = self.ruby_pieces(ruby) if ruby else None
            if reading:
                reading = self.string(reading)
            elif pieces:
                reading = to_hiragana("".join(p.rt if p.rt is not None else p.text
                                              for p in pieces))
            else:
                reading = None
            found = self._infos.put(number, (self.feature(feature),
                                             self.string(base) if base else None,
                                             pieces, reading))
        return found

    def entry_reading(self, number, surface):
        """The reading (hiragana) of a known entry written as `surface`."""
        reading = self.info(number)[3]
        return to_hiragana(surface) if reading is None else reading

    def spelling_entries(self, key):
        """The entries of kana spelling number `key`, as (entry number, left id,
        row start, cost, rank, JLPT level, flags)."""
        found = self._spellings.get(key)
        if found is None:
            first, count = self.xkeys[key * 3 + 1], self.xkeys[key * 3 + 2]
            rows = []
            for number in range(first, first + count):
                left, right, cost, _, _, _, rank, jlpt, flags = _SPELLING.unpack_from(
                    self._map, self._xtokens + number * RECORD)
                rows.append((number, left, 2 + right * self.cc_bwd, cost, rank, jlpt, flags))
            found = self._spellings.put(key, tuple(rows))
        return found

    def spelling_info(self, number):
        """(feature, dictionary form in kana or None, the form with kanji) of a
        kana spelling's entry."""
        _, _, _, feature, base, kanji, _, _, _ = _SPELLING.unpack_from(
            self._map, self._xtokens + number * RECORD)
        return self.feature(feature), self.string(base) if base else None, self.string(kanji)

    def spelling_tail(self, key, plen, length):
        """`length` bytes of kana spelling number `key` after its first `plen`."""
        start = self._strings + self.xkeys[key * 3] + plen
        return self._map[start:start + length]
