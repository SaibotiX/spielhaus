# rooms/world/app/language/text.py — Japanese text helpers: which script a
# character belongs to, kana conversion, sentence punctuation and the cut of
# a paragraph into sentences. Carried over from the Yomu plugin's
# yomu/text.lua. What that file does to walk UTF-8 bytes (chars, len, sub,
# codepoint, encode, set) is gone: a Python str is already a sequence of
# characters, and every position here counts characters from 0.

import re

# The scripts, as inclusive ranges of code points. Kanji are the ideographs,
# their extensions, and the three signs read as kanji: 々 〆 〇.
_HIRAGANA = ((0x3041, 0x309F),)
_KATAKANA = ((0x30A1, 0x30FA), (0x30FC, 0x30FF), (0x31F0, 0x31FF), (0xFF66, 0xFF9F))
_KANJI = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0xF900, 0xFAFF), (0x20000, 0x3FFFF),
          (0x3005, 0x3007))
_ALNUM = ((0x30, 0x39), (0x41, 0x5A), (0x61, 0x7A), (0xFF10, 0xFF19), (0xFF21, 0xFF3A),
          (0xFF41, 0xFF5A))
_SPACES = frozenset(" 　\t\n\r ")


def _one_of(*scripts):
    """A regular expression for one character of the given scripts."""
    ranges = [pair for script in scripts for pair in script]
    return "[" + "".join("\\U%08x-\\U%08x" % pair for pair in ranges) + "]"


_HIRAGANA_CHAR = re.compile(_one_of(_HIRAGANA))
_KATAKANA_CHAR = re.compile(_one_of(_KATAKANA))
_KANJI_CHAR = re.compile(_one_of(_KANJI))
_ALNUM_CHAR = re.compile(_one_of(_ALNUM))
_WORD_CHAR = re.compile(_one_of(_HIRAGANA, _KATAKANA, _KANJI, _ALNUM))
_JAPANESE_CHAR = re.compile(_one_of(_HIRAGANA, _KATAKANA, _KANJI))
_ALL_KANA = re.compile(_one_of(_HIRAGANA, _KATAKANA) + "+")
_ALL_HIRAGANA = re.compile(_one_of(_HIRAGANA) + "+")
_ALL_KATAKANA = re.compile(_one_of(_KATAKANA) + "+")
_ALL_KANJI = re.compile(_one_of(_KANJI) + "+")

_TO_HIRAGANA = {cp: cp - 0x60 for cp in range(0x30A1, 0x30F7)}
_TO_KATAKANA = {cp: cp + 0x60 for cp in range(0x3041, 0x3097)}

# What trim() takes off: the white space of the C locale and the ideographic space.
_TRIMMED = " \t\n\v\f\r　"


def truncate(text, n):
    """The first n characters of a text, with an ellipsis when it was longer."""
    if len(text) <= n:
        return text
    return text[:n] + "…"


def char_type(c):
    """"hira", "kata", "kanji", "alnum", "space" or "punct" for one character
    (the first one of a longer text; "punct" for an empty one)."""
    if _HIRAGANA_CHAR.match(c):
        return "hira"
    if _KANJI_CHAR.match(c):
        return "kanji"
    if _KATAKANA_CHAR.match(c):
        return "kata"
    if _ALNUM_CHAR.match(c):
        return "alnum"
    if c[:1] in _SPACES:
        return "space"
    return "punct"


def is_kanji(c):
    return _KANJI_CHAR.match(c) is not None


def is_word_char(c):
    """Can this character be part of a word (kana, kanji, letter, digit)?"""
    return _WORD_CHAR.match(c) is not None


def has_word_char(text):
    """Does the text hold anything but spaces and punctuation?"""
    return _WORD_CHAR.search(text) is not None


def has_kanji(text):
    return _KANJI_CHAR.search(text) is not None


def is_all_kana(text):
    return _ALL_KANA.fullmatch(text) is not None


def is_all_hiragana(text):
    return _ALL_HIRAGANA.fullmatch(text) is not None


def is_all_katakana(text):
    return _ALL_KATAKANA.fullmatch(text) is not None


def is_all_kanji(text):
    return _ALL_KANJI.fullmatch(text) is not None


def has_japanese(text):
    """Does the text contain any Japanese script (kana or kanji)?"""
    return _JAPANESE_CHAR.search(text) is not None


def to_hiragana(text):
    """Katakana to hiragana (ー and everything else is left alone)."""
    return text.translate(_TO_HIRAGANA)


def to_katakana(text):
    """Hiragana to katakana."""
    return text.translate(_TO_KATAKANA)


def kanji_count(text):
    return len(_KANJI_CHAR.findall(text))


# Sentence punctuation.
# U+203C and U+2049 are written by code point.
TERMINATORS = frozenset("。．！？!?⁈｡" + chr(0x203C) + chr(0x2049))
CLOSERS = frozenset("」』）)】〕〉》”’〟］｣")
OPENERS = frozenset("「『（(【〔〈《“‘〝［｢")
ELLIPSIS = frozenset("…‥")
COMMAS = frozenset("、，,")
# Right after a closing quote these mean the quote is part of a longer
# sentence (「…」と言った, 「…」って, 「…」という).
QUOTE_CONTINUATION = frozenset("とってのがをにはもでなや")


class Range:
    """A stretch of characters: `first` and `last` count from 0, `last` is included."""

    __slots__ = ("first", "last")

    def __init__(self, first, last):
        self.first = first
        self.last = last


def split_sentences(text, max_len=400):
    """Splits a paragraph into sentences: a list of Range, each without the
    spaces around it.

    A sentence ends at 。！？ (with any closing brackets and further marks
    after it), unless a closing quote is followed by a particle that continues
    the sentence. Runs longer than `max_len` without such a mark are cut at a
    comma."""
    out = []
    n = len(text)
    start = 0

    def close(last):
        nonlocal start
        i, j = start, last
        while i <= j and text[i] in _SPACES:
            i += 1
        while j >= i and text[j] in _SPACES:
            j -= 1
        if i <= j:
            out.append(Range(i, j))
        start = last + 1

    k = 0
    while k < n:
        c = text[k]
        if c in TERMINATORS:
            j = k
            while j < n - 1 and (text[j + 1] in TERMINATORS or text[j + 1] in CLOSERS
                                 or text[j + 1] in ELLIPSIS):
                j += 1
            continues = j + 1 < n and text[j] in CLOSERS and text[j + 1] in QUOTE_CONTINUATION
            if not continues:
                close(j)
            k = j + 1
        else:
            if k - start + 1 >= max_len and c in COMMAS:
                close(k)
            k += 1
    if start < n:
        close(n - 1)
    return out


def trim(text):
    """Trims ASCII white space and ideographic spaces from both ends."""
    return text.strip(_TRIMMED)
