# rooms/world/app/language/words.py — what a word of an analysed sentence
# is, and what the analysis asks of a single token: its coarse word class,
# whether it is punctuation, whether it is one of the grammar words every
# sentence is made of, how it conjugates. Carried over from the top of the
# Yomu plugin's yomu/analysis.lua (its section "Tokens" and newWord).

from language.text import has_word_char


class Word:
    """One word of a sentence, as a reader would look it up. A field the
    analysis does not set is None.

      kind      "word" | "name" | "number" | "particle" | "aux" | "punct" | "other"
      cls       noun, verb, adj_i, adj_na, adverb, pronoun, prenoun, conjunction,
                interjection, prefix, suffix, counter, numeral, name, particle,
                copula, aux, symbol, expression
      first, last  the word's tokens (indexes from 0, `last` included);
                head_last is the last token of the word itself, before its endings
      start, len   the word's characters in the text (from 0)
      surface   as written             lemma    dictionary form as the book writes it
      dict_form the dictionary's spelling (kanji_form: its spelling with kanji,
                for a word shown in kana)        reading  of the dictionary form
      surface_reading  reading of the word as written (None when unknown)
      entry     dictionary entry       alternatives  other entries that fit as well
      gloss     meanings for lists     short    the first meaning
      brief     a meaning short enough to stand under a phrase
      steps     conjugation steps (grammar.STEPS entries), in order; step_tokens,
                when not None, has for each step the token that brought it (or None)
      token_readings  for a number with its counter: the reading of each token as
                read together (三 + 百: さん, びゃく)
      form      flags for an English gloss (a dict of name: True)
      content   True for words a reader may need to look up (False or None for
                the others)
      key       identity of the word for the reader's word list
      rank, jlpt  how common it is (1 … 60, 99 not common), JLPT level (5 … 1, 0)
      index     its place among the sentence's words (from 0)
      value, counter  of a number: its value (an int of any size, None when
                the digits are no plain number), and the counter after it
      particle  what a particle does (a grammar.Particle)
    and, True or None each: compound (several tokens the dictionary lists as
    one word), fixed (the form is part of the entry: no endings to attach),
    suru (a noun with する; noun_cls is then the class the noun had),
    potential (読める for 読む), honorific (said politely with お / ご), unknown
    (not in any dictionary), stutter, formal (a formal noun), attributive
    (な before a noun), explaining (の / ん of のだ), copula, kanji_entry
    (`entry` is the kanji's, not a word's)."""

    __slots__ = ("kind", "cls", "first", "last", "head_last", "start", "len", "surface", "lemma",
                 "dict_form", "kanji_form", "reading", "surface_reading", "entry", "alternatives",
                 "gloss", "short", "brief", "steps", "step_tokens", "token_readings", "form",
                 "content", "key", "rank", "jlpt", "index", "value", "counter", "particle",
                 "compound", "fixed", "suru", "noun_cls", "potential", "honorific", "unknown",
                 "stutter", "formal", "attributive", "explaining", "copula", "kanji_entry")

    def __init__(self, tokens, first, last, kind, cls):
        a, b = tokens[first], tokens[last]
        self.kind = kind
        self.cls = cls
        self.first = first
        self.last = self.head_last = last
        self.start = a.start
        self.len = b.start + b.len - a.start
        self.surface = "".join([t.surface for t in tokens[first:last + 1]])
        self.rank = 99
        self.jlpt = 0
        self.lemma = self.dict_form = self.kanji_form = self.reading = None
        self.surface_reading = self.entry = self.alternatives = None
        self.gloss = self.short = self.brief = self.key = self.content = None
        self.steps = self.step_tokens = self.token_readings = self.form = None
        self.index = self.value = self.counter = self.particle = None
        self.compound = self.fixed = self.suru = self.noun_cls = self.potential = None
        self.honorific = self.unknown = self.stutter = self.formal = None
        self.attributive = self.explaining = self.copula = self.kanji_entry = None


_NOUN_CLASSES = {"固有名詞": "name", "代名詞": "pronoun", "数": "numeral", "形容動詞語幹": "adj_na",
                 "非自立": "formal_noun", "特殊": "formal_noun"}
_CLASSES = {"動詞": "verb", "形容詞": "adj_i", "副詞": "adverb", "連体詞": "prenoun",
            "接続詞": "conjunction", "感動詞": "interjection", "フィラー": "interjection",
            "助詞": "particle", "助動詞": "aux", "接頭詞": "prefix", "記号": "symbol"}


def token_class(t):
    """Coarse word class of a token."""
    if t.pos == "名詞":
        if t.pos1 == "接尾":
            return "counter" if t.pos2 == "助数詞" else "suffix"
        return _NOUN_CLASSES.get(t.pos1, "noun")
    return _CLASSES.get(t.pos, "other")


def is_punct(t):
    """Is the token nothing but punctuation and spaces?"""
    if t.is_punct is None:
        t.is_punct = not has_word_char(t.surface)
    return t.is_punct


NOUNISH = frozenset(("noun", "name", "pronoun", "numeral", "suffix", "counter", "adj_na",
                     "formal_noun"))

# Words every sentence is made of: an all-kana stretch of these is grammar,
# never a hidden noun (い + て is not 射手).
_SOLID_VERBS = frozenset((
    "する いる ある なる いう ゆう いく ゆく くる みる やる できる わかる おく しまう くれる "
    "あげる もらう おもう しれる いける くださる なさる おる ござる いたす まいる いただく "
    "おっしゃる いらっしゃる すぎる ちゃう じゃう てる とく").split())
_SOLID_CLASSES = frozenset(("particle", "aux", "symbol", "prenoun", "conjunction", "formal_noun",
                            "pronoun"))
_SOLID_ADJECTIVES = frozenset(("ない", "いい", "よい"))


def is_solid(t):
    c = token_class(t)
    if c in _SOLID_CLASSES:
        return True
    if c == "verb":
        return t.pos1 != "自立" or t.base in _SOLID_VERBS
    if c == "adj_i":
        return t.pos1 != "自立" or t.base in _SOLID_ADJECTIVES
    return False


_GODAN_ROW = {"カ": "ku", "ガ": "gu", "サ": "su", "タ": "tsu", "ナ": "nu", "バ": "bu",
              "マ": "mu", "ラ": "ru", "ワ": "u"}


def conj_of(t):
    """The conjugation class of a token in JMdict's terms: ("v1", None),
    ("v5", its row or None), ("vs", None), ("vk", None), or (None, None)."""
    ct = t.ctype
    if not ct:
        return None, None
    if ct.startswith("一段"):
        return "v1", None
    if ct.startswith("五段"):
        # 五段・カ行イ音便: what stands between ・ and the first 行
        row, found, _ = ct[3:].partition("行")
        return "v5", _GODAN_ROW.get(row) if found and ct[2:3] == "・" else None
    if ct.startswith("サ変"):
        return "vs", None
    if ct.startswith("カ変"):
        return "vk", None
    return None, None
