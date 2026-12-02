# rooms/world/app/language/furigana.py — the book's own furigana as the
# tokenizer uses them: readings in the form they are compared in, the groups
# of characters a book prints one reading for, and what a word costs extra
# when its reading contradicts them. Carried over from yomu/tokenizer.lua
# (normalizeReading, prepareRuby, rubyCheck) and, for the groups the analysis
# reads from, from yomu/analysis.lua (rubyGroups).
#
# The book's furigana for a text are a list of (start, length, rt): `start`
# and `length` count characters (from 0), `rt` is the reading printed there.

import re

from language.text import is_all_kana, is_kanji, to_hiragana

# A reading that contradicts the book's furigana / a word that cuts through a
# group of characters the book gives one reading for.
RUBY_MISMATCH = 10000
RUBY_SPLIT = 8000

_C_SPACES = " \t\n\v\f\r"
_SMALL_KANA = {"ぁ": "あ", "ぃ": "い", "ぅ": "う", "ぇ": "え", "ぉ": "お", "っ": "つ",
               "ゃ": "や", "ゅ": "ゆ", "ょ": "よ", "ゎ": "わ"}


def _normalizing():
    """One table for: katakana to hiragana, no spaces, small kana as large ones."""
    table = {ord(c): None for c in _C_SPACES + "　"}
    table.update({ord(small): large for small, large in _SMALL_KANA.items()})
    for cp in range(0x30A1, 0x30F7):
        hira = chr(cp - 0x60)
        table[cp] = _SMALL_KANA.get(hira, hira)
    return table


_NORMALIZE = _normalizing()
_NO_C_SPACES = {ord(c): None for c in _C_SPACES}


def normalize_reading(reading):
    """A reading in the form readings are compared in: hiragana, small kana
    as large ones (books printed in the old style write きよう for きょう), no
    spaces."""
    return reading.translate(_NORMALIZE)


class Group:
    """Characters `first`..`last` of a text (from 0, `last` included), for
    which the book prints one reading: `rt` is that reading in the form its
    user compares or shows, `shown` what the book prints (None in the
    tokenizer's groups)."""

    __slots__ = ("first", "last", "rt", "shown")

    def __init__(self, first, last, rt, shown=None):
        self.first = first
        self.last = last
        self.rt = rt
        self.shown = shown


def _per_character(groups, n):
    """A list with, for each character of a text of n, the Group it belongs
    to or None (a later group wins where two overlap); None without groups."""
    if not groups:
        return None
    by_char = [None] * n
    for g in groups:
        for k in range(g.first, g.last + 1):
            by_char[k] = g
    return by_char


def lattice_groups(ruby, n):
    """The book's furigana prepared for the lattice: only readings in kana
    count, in their compared form."""
    groups = []
    for start, length, rt in ruby or ():
        first, last = start, start + length - 1
        rt = normalize_reading(rt) if rt else ""
        if 0 <= first <= last < n and rt and is_all_kana(rt.replace("ー", "あ")):
            groups.append(Group(first, last, rt))
    return _per_character(groups, n)


def reading_groups(ruby, n):
    """The book's furigana for the analysis: `rt` is the printed reading in
    hiragana (small kana kept: it is shown), `shown` the reading as printed."""
    groups = []
    for start, length, rt in ruby or ():
        first, last = start, start + length - 1
        if 0 <= first <= last < n and rt and normalize_reading(rt):
            groups.append(Group(first, last, to_hiragana(rt.translate(_NO_C_SPACES)), rt))
    return _per_character(groups, n)


def _is_kana(c):
    return "ぁ" <= c <= "ゟ" or "ァ" <= c <= "ヿ"


class Fit:
    """What the book's furigana say about a word that spans some of them:
    a reading fits when it is `expected` (no kanji without furigana in the
    word) or matches `pattern` (such kanji take any non-empty reading)."""

    __slots__ = ("expected", "pattern")

    def __init__(self, expected, pattern):
        self.expected = expected
        self.pattern = pattern

    def cost(self, reading):
        """0 when the reading fits the furigana, RUBY_MISMATCH otherwise."""
        reading = normalize_reading(reading)
        if self.pattern is None:
            return 0 if reading == self.expected else RUBY_MISMATCH
        return 0 if self.pattern.fullmatch(reading) else RUBY_MISMATCH


def span_fit(by_char, text, first, last):
    """How the furigana judge a word over characters first..last: 0 (nothing
    to compare), RUBY_SPLIT (the word cuts through a group), or a Fit that
    gives the cost for a reading."""
    parts, wild, found = [], False, False
    k = first
    while k <= last:
        g = by_char[k]
        if g is not None:
            if g.first < first or g.last > last:
                return RUBY_SPLIT
            parts.append(g.rt)
            found = True
            k = g.last + 1
            continue
        c = text[k]
        if _is_kana(c):
            parts.append(normalize_reading(c))
        elif is_kanji(c):
            parts.append(None)
            wild = True
        else:
            return 0
        k += 1
    if not found:
        return 0
    if not wild:
        return Fit("".join(parts), None)
    pattern = "".join(".+" if p is None else re.escape(p) for p in parts)
    return Fit(None, re.compile(pattern, re.DOTALL))
