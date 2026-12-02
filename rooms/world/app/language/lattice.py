# rooms/world/app/language/lattice.py — the cheapest way to cut a piece of
# text into words: every dictionary word and unknown word that starts at each
# character, and the path through them with the lowest sum of word costs and
# IPADIC connection costs. Carried over from Tokenizer:viterbi in the Yomu
# plugin's yomu/tokenizer.lua, which follows kuromoji's ViterbiBuilder and
# ViterbiSearcher: it must find exactly the path they find.
# License: a port of parts of kuromoji.js, itself a port of kuromoji
# (https://github.com/atilika/kuromoji), carried over via the Yomu plugin;
# both are in the README's Third-party table. Unlike the rest of the
# repository this file is under the Apache License 2.0; the licenses and
# notices of both projects are in this folder: LICENSE-kuromoji-js,
# NOTICE-kuromoji-js, LICENSE-kuromoji and NOTICE-kuromoji.
#
# The original builds the whole lattice and then walks it; here a node gets
# its best cost the moment it is made. That is the same search: a node's
# predecessors all end where it starts, so they are complete by then, and
# they are tried in the original's order (the words of the repair after all
# others), which decides between ways of equal cost.

from language import furigana
from language import spellings

# What a node is: a dictionary entry, an unknown word (a run of characters of
# one class), a kana spelling, or a part of an unknown hiragana run. The last
# two exist only when repairing.
KNOWN, UNKNOWN, SPELLING, SHORT = 0, 1, 2, 3
_START = -1

# A node is a tuple; these are its fields.
COST, ROW, BACK, POS, LEN, KIND, NUMBER = range(7)
#   COST    the cheapest way from the start of the piece through this node
#   ROW     where the row of its right id starts in the connection costs
#   BACK    the node before it on that way
#   POS     the character of the piece it starts at; LEN its length
#   KIND    see above; NUMBER its entry in the dictionary section of that kind

_UNREACHABLE = float("inf")


class Scan:
    """A text prepared for the lattice: its UTF-8 bytes (the trie is walked
    byte by byte) with the offset of every character, the class of every
    character, where the run of that class ends, and whether the text holds
    a NUL character."""

    __slots__ = ("text", "data", "offsets", "classes", "run_end", "nul")

    def __init__(self, dic, text):
        n = len(text)
        self.text = text
        self.nul = "\0" in text
        self.data = text.encode("utf-8", "surrogatepass")
        if n and "\u0800" <= min(text) and max(text) <= "\uffff":
            # kana, kanji and their punctuation: three bytes each
            self.offsets = list(range(0, 3 * n + 1, 3))
        else:
            at = 0
            self.offsets = offsets = [0]
            for c in text:
                at += 1 if c < "\x80" else 2 if c < "ࠀ" else 3 if c < "\U00010000" else 4
                offsets.append(at)
        # kuromoji takes everything outside UCS-2 as the default class
        charcat, default = dic.charcat, dic.default_class
        self.classes = classes = [charcat[cp] if cp < 0x10000 else default
                                  for cp in map(ord, text)]
        self.run_end = run_end = list(range(n))
        for k in range(n - 2, -1, -1):
            if classes[k] == classes[k + 1]:
                run_end[k] = run_end[k + 1]


def best_path(dic, scan, i, j, by_char=None, repair=None):
    """The cheapest path through text[i..j] (one piece of text up to 、 or 。):
    the list of its nodes. `by_char` are the book's furigana (see
    furigana.lattice_groups): a reading that contradicts them costs more.
    With `repair` (see spellings.plan) the kana spellings and the parts of
    unknown hiragana runs are in the lattice too."""
    n = j - i + 1
    text, data, offsets, nul = scan.text, scan.data, scan.offsets, scan.nul
    base, check, trie_n, cc = dic.base, dic.check, dic.trie_n, dic.cc
    classes = dic.classes
    run_cost = spellings.KANA_COST["unknown_run"]
    ends = [None] * (n + 1)         # ends[p]: the nodes that end p characters into the piece
    late = [None] * (n + 1)         # ... those of the repair: tried after all others
    ends[0] = [(0, 2, None, 0, 0, _START, 0)]
    last_end = 1
    pos = 0                         # the character of the piece where words are being started
    befores = ends[0]               # the nodes that end there, in the order they are tried
    ways = {}                       # left id -> (cost of the best way to pos, its last node)

    def add(nodes, entries, wlen, kind, extra):
        """Appends a node for each of the entries, which start at pos."""
        for number, left, row, cost in entries:
            way = ways.get(left)
            if way is None:
                best, back = _UNREACHABLE, None
                for before in befores:
                    c = before[0] + cc[before[1] + left]
                    if c < best:
                        best, back = c, before
                way = ways[left] = (best, back)
            nodes.append((way[0] + cost + extra, row, way[1], pos, wlen, kind, number))

    def at(table, last):
        """The list of the table's nodes that end `last` characters into the piece."""
        nonlocal last_end
        if last > last_end:
            last_end = last
        if table[last] is None:
            table[last] = []
        return table[last]

    for pos in range(n):
        a = i + pos
        befores = (ends[pos] or []) + (late[pos] or [])
        ways = {}
        # every dictionary word that starts here (common prefix search in the trie)
        found = False
        touched = False             # the book prints furigana inside a..k
        parent = 0
        b = offsets[a]
        for k in range(a, j + 1):
            if nul and text[k] == "\0":
                # no word holds a NUL: its byte is what ends a word in the trie
                # (the original walks on from there, back at the root)
                break
            stop = offsets[k + 1]
            while b < stop:
                child = base[parent] + data[b]
                if child < 0 or child >= trie_n or check[child] != parent:
                    break
                parent = child
                b += 1
            if b < stop:
                break
            if by_char is not None and by_char[k] is not None:
                touched = True
            grand = base[parent]
            if grand < 0 or grand >= trie_n or check[grand] != parent:
                continue
            value = base[grand]
            if value > 0:
                continue
            found = True
            entries = dic.entries(-value - 1)
            if not entries:
                continue
            wlen = k - a + 1
            nodes = at(ends, pos + wlen)
            if not touched:
                add(nodes, entries, wlen, KNOWN, 0)
                continue
            fit = furigana.span_fit(by_char, text, a, k)
            fixed = isinstance(fit, int)
            for entry in entries:
                extra = fit if fixed else fit.cost(dic.entry_reading(entry[0], ""))
                add(nodes, (entry,), wlen, KNOWN, extra)

        # unknown words
        cid = scan.classes[a]
        cls = classes[cid] if cid < len(classes) else classes[dic.default_class]
        if (not found or cls.invoke) and cls.unknown is not None:
            wlen = min(scan.run_end[a], j) - a + 1 if cls.group else 1
            extra = 0
            if by_char is not None:
                # an unknown word may not cut through a furigana group either
                g1, g2 = by_char[a], by_char[a + wlen - 1]
                if (g1 is not None and g1.first < a) or (g2 is not None and g2.last > a + wlen - 1):
                    extra = furigana.RUBY_SPLIT
            # kuromoji takes a whole run of hiragana as one unknown word, at the
            # price of a short one (known words inside the run, particles
            # included, become part of one "noun"). When repairing, every
            # length is offered and long ones cost more, so the run ends where
            # known words begin.
            split_run = repair is not None and wlen > 1 and cls.name == "HIRAGANA"
            if split_run and wlen > 2:
                extra += run_cost * (wlen - 2)
            add(at(ends, pos + wlen), cls.unknown, wlen, UNKNOWN, extra)
            if split_run:
                for short in range(1, min(spellings.MAX_SHORT_RUN, wlen - 1) + 1):
                    more = run_cost * (short - 2) if short > 2 else 0
                    add(at(late, pos + short), cls.unknown, short, SHORT, more)

        # kana spellings of words IPADIC only has with kanji
        if repair is not None and a in repair.open:
            for wlen, key, extra in spellings.spellings_at(dic, text, repair, a, j):
                for number, left, row, cost, rank, jlpt, flags in dic.spelling_entries(key):
                    cost += spellings.kana_cost(wlen, rank, jlpt, flags)
                    add(at(late, pos + wlen), ((number, left, row, cost),), wlen, SPELLING, extra)

    # the end of the piece: its left id is 0, and so is its cost
    best, back = _UNREACHABLE, None
    for before in (ends[last_end] or []) + (late[last_end] or []):
        c = before[0] + cc[before[1]]
        if c < best:
            best, back = c, before
    path = []
    while back is not None and back[KIND] != _START:
        path.append(back)
        back = back[BACK]
    if back is None:
        return []
    path.reverse()
    return path
