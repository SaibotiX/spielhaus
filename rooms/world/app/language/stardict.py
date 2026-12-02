# rooms/world/app/language/stardict.py — a small in-process StarDict reader:
# it reads the files of a StarDict dictionary itself, so that explaining a
# sentence (dozens of lookups) starts no other program. Carries over
# yomu/stardict.lua of the Yomu plugin.
#
#   * .idx and .syn are memory-mapped; a definition is read from the .dict
#     at its offset, so no file is ever in memory as a whole,
#   * the position of every index entry is found once, at load(), and kept as
#     one number per entry in an array (never one object per entry),
#   * a lookup is a binary search using StarDict's own collation.
#
# Supported: .ifo + .idx (32 or 64-bit offsets) + optional .syn + .dict,
# either plain or as .dict.dz (dictzip, see dictzip.py).
#
# Apart from the names (snake_case; several results come back as a tuple) the
# port differs from the Lua where the Lua trusts the files:
#   * there is no cache of the positions on disk (finding them takes a
#     fraction of a second here) and no fallback to reading a file that
#     cannot be mapped;
#   * the .dict is not mapped but read where a definition lies: lookups all
#     over a mapped file leave most of it resident (several times the
#     memory of a read), and a mapped file that shrinks ends the process, where a
#     short read ends in an exception;
#   * the files come from outside, so what the Lua reads past the end of, or
#     answers with an empty text, is a named exception here: an index that
#     ends inside an entry, an entry that lies outside the .dict, a synonym
#     that names no entry, a damaged .dict.dz. An entry larger than
#     MAX_DEFINITION and more than MAX_MATCHES entries under one word are
#     refused the same way: memory stays bounded whatever the files say;
#   * load() raises instead of returning false and a reason;
#   * text that is not UTF-8 is read with U+FFFD for the damaged bytes, so
#     that what leaves this module is always text that can be written out.
# No message of an exception quotes a file's content.

import mmap
import os
from array import array

from language import dictzip

# A .ifo file is a few lines; a definition is one entry of a dictionary.
MAX_IFO = 1 << 20
MAX_DEFINITION = 1 << 20
# The largest number of entries one lookup may find (the dictionaries of the
# house have at most a few hundred readings alike).
MAX_MATCHES = 10000

_IFO_MAGIC = b"StarDict's dict ifo file"
_MAX_DEPTH = 16


class DictionaryError(Exception):
    """A dictionary this reader cannot use."""


class DamagedDictionary(DictionaryError):
    """A dictionary file that is cut off or contradicts itself."""


class Match:
    """One result of StarDict.lookup: the entry's number, and whether a synonym led to it."""

    __slots__ = ("index", "syn")

    def __init__(self, index, syn):
        self.index = index
        self.syn = syn


def _open_file(path):
    """The file opened for reading at any offset, and its size; None when it
    is missing or empty."""
    try:
        handle = open(path, "rb", buffering=0)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    try:
        size = os.fstat(handle.fileno()).st_size
    except OSError:
        handle.close()
        raise
    if size == 0:
        handle.close()
        return None
    return handle, size


def _map_file(path):
    """The file's bytes as a read-only map; None when it is missing or empty."""
    opened = _open_file(path)
    if opened is None:
        return None
    with opened[0] as handle:
        return mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)


def _read_ifo(path):
    """The key=value lines of a .ifo file; None when it is not StarDict's."""
    try:
        with open(path, "rb") as handle:
            content = handle.read(MAX_IFO + 1)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    if len(content) > MAX_IFO or not content.startswith(_IFO_MAGIC):
        return None
    info = {}
    for line in content.replace(b"\r", b"\n").split(b"\n"):
        key, equals, value = line.partition(b"=")
        # a key is letters, digits and underscores (bytes.isalnum is ASCII only)
        if equals and key.replace(b"_", b"a").isalnum():
            info[key.decode("ascii")] = value.decode("utf-8", "replace")
    return info


def _count(value):
    """A number of a .ifo line (plain digits), or None."""
    value = (value or "").strip(" \t\n\v\f\r")
    if value.isascii() and value.isdigit() and len(value) <= 18:
        return int(value)
    return None


def _text(data):
    return data.decode("utf-8", "replace")


def _scan_offsets(view, extra, label):
    """Position of every entry of an index file. `extra` is the number of
    bytes after each NUL-terminated word."""
    size = len(view)
    wide = size >= 1 << 32 or array("I").itemsize < 4
    offsets = array("Q" if wide else "I")
    append, find, step = offsets.append, view.find, extra + 1
    at = 0
    while at < size:
        end = find(b"\0", at)
        if end < 0 or end + step > size:
            raise DamagedDictionary(label + " ends in the middle of an entry")
        append(at)
        at = end + step
    # The scan read every page of the map once; lookups touch few of them.
    # The pages are given back, so that only what is used stays resident. It
    # is advice: a system that will not take it changes no answer.
    if hasattr(mmap, "MADV_DONTNEED"):
        try:
            view.madvise(mmap.MADV_DONTNEED)
        except OSError:
            pass
    return offsets


def _word_at(view, at):
    return view[at:view.find(b"\0", at)]


def _collation_key(word):
    # StarDict's order: ASCII letters compared without case, then the plain
    # bytes to break ties (bytes.lower changes ASCII letters only)
    return word.lower(), word


def _lower_bound(offsets, view, key):
    """The first entry that is not smaller than the key."""
    wanted = _collation_key(key)
    lo, hi = 0, len(offsets)
    while lo < hi:
        mid = (lo + hi) // 2
        if wanted > _collation_key(_word_at(view, offsets[mid])):
            lo = mid + 1
        else:
            hi = mid
    return lo


def _equal_range(offsets, view, key, label):
    """The range [first, last) of entries equal to the key."""
    first = _lower_bound(offsets, view, key)
    last, count, ended = first, len(offsets), key + b"\0"
    while last < count and view[offsets[last]:offsets[last] + len(ended)] == ended:
        last += 1
        if last - first > MAX_MATCHES:
            raise DamagedDictionary("%s has more than %d entries under one word"
                                    % (label, MAX_MATCHES))
    return first, last


def _any_prefix(offsets, view, key):
    """Does any entry of an index start with the key?"""
    lo, count, folded = _lower_bound(offsets, view, key), len(offsets), key.lower()
    # entries sharing the prefix without regard to case follow each other from lo
    while lo < count:
        start = view[offsets[lo]:offsets[lo] + len(key)]
        if start.lower() != folded:
            return False
        if start == key:
            return True
        lo += 1
    return False


def _key_bytes(word):
    """The word as an index spells it, or None for a word no index can hold."""
    try:
        key = word.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return None if b"\0" in key else key


class StarDict:
    """One dictionary: its .ifo is read by open(), its other files are opened by load()."""

    __slots__ = ("name", "ifo_path", "base", "id", "info", "wordcount", "synwordcount",
                 "offset_bits", "sametypesequence", "role", "loaded", "load_error", "idx_n",
                 "syn_n", "_idx", "_idx_offsets", "_idx_extra", "_syn", "_syn_offsets",
                 "_dict", "_dict_size", "_dz", "_failure")

    def __init__(self, ifo_path, info):
        base = ifo_path[:-4] if ifo_path.endswith(".ifo") else ifo_path
        self.name = info["bookname"]
        self.ifo_path = ifo_path
        self.base = base
        self.id = base
        self.info = info
        self.wordcount = _count(info.get("wordcount")) or 0
        self.synwordcount = _count(info.get("synwordcount")) or 0
        self.offset_bits = _count(info.get("idxoffsetbits")) or 32
        self.sametypesequence = info.get("sametypesequence")
        self.role = None
        self.loaded = None
        self.load_error = None
        self._failure = None
        self._forget()

    @classmethod
    def open(cls, ifo_path):
        """A dictionary from its .ifo file (nothing else is read yet); None if
        it is not a StarDict .ifo."""
        info = _read_ifo(ifo_path)
        if info is None or "bookname" not in info:
            return None
        return cls(ifo_path, info)

    def _forget(self):
        self._idx = self._syn = self._dict = self._dz = None
        self._idx_offsets = self._syn_offsets = None
        self._idx_extra, self._dict_size = 8, 0
        self.idx_n = 0
        self.syn_n = None

    def _unmap(self):
        for held in (self._idx, self._syn, self._dict):
            if held is not None:
                held.close()
        self._forget()

    def _label(self):
        return os.path.basename(self.base)

    def load(self):
        """Map the files and find the entry positions. Safe to call again.

        True when the dictionary can be used; otherwise a DictionaryError says
        why (its text is kept in load_error, and a further call raises it again).
        """
        if self.loaded is not None:
            if self.loaded:
                return True
            raise self._failure(self.load_error)
        try:
            try:
                self._map_files()
            except (OSError, ValueError) as error:
                raise DictionaryError("%s cannot be read (%s)"
                                      % (self._label(), type(error).__name__)) from None
        except BaseException as error:
            self._unmap()
            if isinstance(error, DictionaryError):
                self.loaded, self.load_error, self._failure = False, str(error), type(error)
            raise
        self.loaded = True
        return True

    def _map_files(self):
        label = self._label()
        self._idx = _map_file(self.base + ".idx")
        if self._idx is None:
            raise DictionaryError("no uncompressed .idx file")
        self._idx_extra = 12 if self.offset_bits == 64 else 8
        self._idx_offsets = _scan_offsets(self._idx, self._idx_extra, label + ".idx")
        self.idx_n = len(self._idx_offsets)
        self._syn = _map_file(self.base + ".syn")
        if self._syn is not None:
            self._syn_offsets = _scan_offsets(self._syn, 4, label + ".syn")
            self.syn_n = len(self._syn_offsets)
        opened = _open_file(self.base + ".dict")
        if opened is not None:
            self._dict, self._dict_size = opened
            return
        opened = _open_file(self.base + ".dict.dz")
        if opened is None:
            raise DictionaryError("no readable .dict file")
        self._dict, self._dict_size = opened
        try:
            self._dz = dictzip.Dictzip(self._read_dict, self._dict_size)
        except dictzip.InflateError as error:
            raise DamagedDictionary("%s.dict.dz: %s" % (label, error)) from None

    def _read_dict(self, offset, size):
        return os.pread(self._dict.fileno(), size, offset)

    def close(self):
        """Let go of the files; load() maps them again."""
        self._unmap()
        self.loaded = None

    def _need_loaded(self):
        if not self.loaded:
            raise DictionaryError(self._label() + " is not loaded")

    def entry_info(self, i):
        """Headword, data offset and data size of index entry i (0-based)."""
        self._need_loaded()
        if not 0 <= i < self.idx_n:
            raise IndexError("no index entry %d" % i)
        view, at = self._idx, self._idx_offsets[i]
        end = view.find(b"\0", at)
        word = _text(view[at:end])
        split = end + 1 + self._idx_extra - 4
        offset = int.from_bytes(view[end + 1:split], "big")
        return word, offset, int.from_bytes(view[split:split + 4], "big")

    def read_raw(self, offset, size):
        """`size` bytes of the definitions, from `offset`."""
        self._need_loaded()
        if offset < 0 or size < 0:
            raise ValueError("a negative offset or size")
        label = self._label()
        if size > MAX_DEFINITION:
            raise DamagedDictionary("%s has an entry of more than %d bytes"
                                    % (label, MAX_DEFINITION))
        if self._dz is not None:
            try:
                return self._dz.read(offset, size)
            except dictzip.InflateError as error:
                raise DamagedDictionary("%s.dict.dz: %s" % (label, error)) from None
        # a file that shrank after it was opened gives a short read: the same damage
        data = self._read_dict(offset, size) if offset + size <= self._dict_size else b""
        if len(data) != size:
            raise DamagedDictionary(label + ".dict is shorter than the index says")
        return data

    def definition(self, i):
        """The definition of index entry i (0-based): text, type character."""
        _word, offset, size = self.entry_info(i)
        data = self.read_raw(offset, size)
        sts = self.sametypesequence
        if sts is not None and len(sts) == 1:
            return _text(data), sts
        if sts is None:
            # each field starts with its type character: take the first text field
            rest = data[1:]
            end = rest.find(b"\0")
            return _text(rest if end < 0 else rest[:end]), _text(data[:1])
        # several types: the first field ends at a NUL
        end = data.find(b"\0")
        return _text(data if end < 0 else data[:end]), sts[:1]

    def lookup(self, word):
        """Exact lookup: a list of Match (0-based entry numbers), entries with
        that headword first, then entries reached through a synonym."""
        res = []
        key = _key_bytes(word)
        if not self.loaded or key is None:
            return res
        seen = set()
        first, last = _equal_range(self._idx_offsets, self._idx, key, self._label() + ".idx")
        for i in range(first, last):
            seen.add(i)
            res.append(Match(i, False))
        if self._syn is not None:
            view, offsets, skip = self._syn, self._syn_offsets, len(key) + 1
            first, last = _equal_range(offsets, view, key, self._label() + ".syn")
            for s in range(first, last):
                at = offsets[s] + skip
                i = int.from_bytes(view[at:at + 4], "big")
                if i >= self.idx_n:
                    raise DamagedDictionary(self._label() + ".syn names an entry past the index")
                if i not in seen:
                    seen.add(i)
                    res.append(Match(i, True))
        return res

    def has_prefix(self, prefix):
        """Does any headword or synonym begin with this prefix?"""
        key = _key_bytes(prefix)
        if not self.loaded or key is None:
            return False
        if _any_prefix(self._idx_offsets, self._idx, key):
            return True
        return self._syn is not None and _any_prefix(self._syn_offsets, self._syn, key)


def _collect_ifos(path, out, seen, depth):
    try:
        listing = os.scandir(path)
    except (FileNotFoundError, NotADirectoryError):
        return
    with listing:
        # a link may lead back into the folder it lies in: no folder is read
        # twice, and none that lies deeper than any dictionary would
        status = os.stat(path)
        if (status.st_dev, status.st_ino) in seen or depth > _MAX_DEPTH:
            return
        seen.add((status.st_dev, status.st_ino))
        for entry in listing:
            if entry.name == "res":
                continue
            if entry.is_dir():
                _collect_ifos(entry.path, out, seen, depth + 1)
            elif entry.is_file() and entry.name.endswith(".ifo"):
                out.append(entry.path)


def find_ifos(path, out=None):
    """All .ifo files below a folder, sorted (added to `out` when given)."""
    out = [] if out is None else out
    _collect_ifos(path, out, set(), 0)
    out.sort(key=os.fsencode)
    return out
