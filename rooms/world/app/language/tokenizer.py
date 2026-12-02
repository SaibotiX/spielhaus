# rooms/world/app/language/tokenizer.py — Japanese morphological analysis: a
# sentence cut into the words IPADIC knows, each with its part of speech,
# conjugation, dictionary form, reading and furigana. Carried over from the
# Yomu plugin's yomu/tokenizer.lua, itself a port of the kuromoji tokenizer:
# it finds exactly the tokens kuromoji.js finds. The dictionary file is read
# by language/ipadic.py, the search is language/lattice.py.
# License: a port of parts of kuromoji.js, itself a port of kuromoji
# (https://github.com/atilika/kuromoji), carried over via the Yomu plugin;
# both are in the README's Third-party table. Unlike the rest of the
# repository this file is under the Apache License 2.0; the licenses and
# notices of both projects are in this folder: LICENSE-kuromoji-js,
# NOTICE-kuromoji-js, LICENSE-kuromoji and NOTICE-kuromoji.
#
#     tk = tokenizer.Tokenizer.open("/path/to/ipadic.dat")
#     tokens, used_kana = tk.tokenize("昨日の夜、夢を見た。")   # a list, and a flag
#     for t in tokens: t.surface, t.pos, t.base, t.reading
#     # 昨日 名詞 昨日 きのう / の 助詞 の の / 夜 名詞 夜 よる / … / 見 動詞 見る み / た 助動詞 た た
#
# open() raises IpadicError when the file is missing or is not a YOMUDIC2
# file. One tokenizer serves the whole program; close() gives the map back.
#
# Two things go beyond kuromoji, and only when asked for:
#   * kana=True also offers the kana spellings of words IPADIC only has with
#     kanji (あたま for 頭), see language/spellings.py. Such a token has
#     kana_spelling = True and kanji = the usual spelling (頭).
#   * ruby=[(start, length, rt), …], the book's own furigana (characters from
#     0): readings that contradict them cost extra, so the analysis follows
#     the book (a name read as the furigana printed above it, not with the
#     reading the dictionary would choose for its kanji).
#
# Not carried over: finding the dictionary inside KOReader, the
# one shared tokenizer per path (the caller keeps the one it opened), and
# toHtml (a page builds its ruby elements from segments() itself).

import re

from language import lattice
from language import spellings
from language.ipadic import Ipadic, IpadicError, Piece
from language.furigana import RUBY_MISMATCH, RUBY_SPLIT
from language.furigana import lattice_groups, normalize_reading
from language.spellings import KANA_COST
from language.text import to_hiragana

_CUT = re.compile("[、。]")


class Token:
    """One word of a tokenized text. `start` and `len` are in characters of
    the text (from 0). `known` is False for a word that is not in the
    dictionary: it has no `reading`. `pos`, `pos1`, `pos2`, `pos3`, `ctype`
    and `cform` are IPADIC's part of speech and conjugation (None where it
    has "*"), `base` is the dictionary form, `reading` is in hiragana, `ruby`
    is a tuple of Piece (None when the word needs no furigana; shared between
    tokens: not to be changed). `kana_spelling` and `kanji` are None but for
    a kana spelling.

    The last four fields are the analysis's own notes on a token
    (language/analysis.py keeps them here, as the plugin does)."""

    __slots__ = ("surface", "start", "len", "known", "pos", "pos1", "pos2", "pos3", "ctype",
                 "cform", "base", "reading", "ruby", "kana_spelling", "kanji",
                 "is_punct", "final_reading", "from_book", "base_reading")

    def __init__(self, surface, start, known, feature, base, reading, ruby=None, kanji=None):
        self.surface = surface
        self.start = start
        self.len = len(surface)
        self.known = known
        self.pos = feature.pos
        self.pos1 = feature.pos1
        self.pos2 = feature.pos2
        self.pos3 = feature.pos3
        self.ctype = feature.ctype
        self.cform = feature.cform
        self.base = base
        self.reading = reading
        self.ruby = ruby
        self.kana_spelling = None if kanji is None else True
        self.kanji = kanji
        self.is_punct = self.final_reading = self.from_book = self.base_reading = None


class Morpheme:
    """A dictionary entry with a given surface: part of speech and
    conjugation as in a Token, the dictionary form, the reading and the
    entry's cost."""

    __slots__ = ("pos", "pos1", "pos2", "pos3", "ctype", "cform", "base", "reading", "cost")

    def __init__(self, feature, base, reading, cost):
        self.pos = feature.pos
        self.pos1 = feature.pos1
        self.pos2 = feature.pos2
        self.pos3 = feature.pos3
        self.ctype = feature.ctype
        self.cform = feature.cform
        self.base = base
        self.reading = reading
        self.cost = cost


class Tokenizer:
    """A tokenizer over an opened dictionary (ipadic.Ipadic); open() makes
    one from the file's path."""

    def __init__(self, dic):
        self.dic = dic
        self.path = dic.path

    @classmethod
    def open(cls, path):
        """Opens the dictionary (the plugin's ipadic.dat); IpadicError
        when it is missing or not usable."""
        return cls(Ipadic(path))

    def close(self):
        self.dic.close()

    def tokenize(self, text, kana=False, ruby=None):
        """Tokenizes a text like kuromoji's Tokenizer.tokenize: the text is
        cut after every 、 and 。, and each piece gets its best path. Without
        options the result is exactly kuromoji's. Returns the list of Token,
        and whether the repair with kana=True changed the cut (a kana spelling
        was used, or a part of an unknown run of hiragana)."""
        dic = self.dic
        n = len(text)
        out = []
        used_kana = False
        if n == 0:
            return out, used_kana
        scan = lattice.Scan(dic, text)
        by_char = lattice_groups(ruby, n)
        want_kana = kana and dic.xkeys is not None
        i = 0
        while i < n:
            cut = _CUT.search(text, i)
            j = cut.start() if cut else n - 1
            path = lattice.best_path(dic, scan, i, j, by_char)
            if want_kana:
                # where the plain analysis is made of pieces that are not solid
                # grammar words, a kana spelling may take their place
                words = [(i + node[lattice.POS], i + node[lattice.POS] + node[lattice.LEN] - 1,
                          node[lattice.NUMBER] if node[lattice.KIND] == lattice.KNOWN else None)
                         for node in path]
                repair = spellings.plan(dic, text, i, j, words)
                if repair is not None:
                    repaired = lattice.best_path(dic, scan, i, j, by_char, repair)
                    if any(node[lattice.KIND] >= lattice.SPELLING for node in repaired):
                        path, used_kana = repaired, True
            for node in path:
                out.append(self._token(text, i + node[lattice.POS], node))
            i = j + 1
        return out, used_kana

    def _token(self, text, start, node):
        dic = self.dic
        kind, number = node[lattice.KIND], node[lattice.NUMBER]
        surface = text[start:start + node[lattice.LEN]]
        if kind == lattice.KNOWN:
            feature, base, ruby, reading = dic.info(number)
            return Token(surface, start, True, feature, surface if base is None else base,
                         to_hiragana(surface) if reading is None else reading, ruby)
        if kind == lattice.SPELLING:
            feature, base, kanji = dic.spelling_info(number)
            reading = to_hiragana(surface)
            return Token(surface, start, True, feature, reading if base is None else base,
                         reading, None, kanji)
        return Token(surface, start, False, dic.unknown_feature(number), surface, None)

    def exact(self, surface):
        """The dictionary entries with exactly this surface: a list of Morpheme."""
        dic = self.dic
        out = []
        for number, _, _, cost in dic.lookup(surface):
            feature, base, _, reading = dic.info(number)
            out.append(Morpheme(feature, surface if base is None else base,
                                to_hiragana(surface) if reading is None else reading, cost))
        return out

    def segments(self, text, tokens=None):
        """The furigana of a text as ruby segments, one per token as kuromoji
        cuts the text: a list of Piece (昨日 with rt
        きのう, の with rt None, …). Neighbouring plain text is merged.
        `tokens` are the tokens of tokenize(text), when the caller has them."""
        if tokens is None:
            tokens, _ = self.tokenize(text)
        segs = []
        for tok in tokens:
            for p in tok.ruby or (Piece(tok.surface),):
                if p.rt is None and segs and segs[-1].rt is None:
                    segs[-1].text += p.text
                elif p.text != "" or p.rt is not None:
                    segs.append(Piece(p.text, p.rt))
        return segs
