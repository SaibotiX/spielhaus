# rooms/world/app/language/spellings.py — beyond kuromoji: the kana spellings
# of words IPADIC only has with kanji (あたま for 頭). Books for young readers
# write many words in kana, which plain IPADIC cuts into pieces (あ + たま).
# This module decides where such a spelling may take the place of what the
# plain analysis found, and what it costs in the lattice. Carried over from
# the part of yomu/tokenizer.lua headed "Beyond kuromoji".

from language.text import to_hiragana

# Extra cost of a kana spelling. A short one is easily a particle and the
# start of the next word (は + な, not 花), and a rare word is hardly ever
# written in kana, so both must be clearly better than what IPADIC finds on
# its own; an everyday word (N5/N4) is written in kana all the time.
KANA_COST = {
    "len": {2: 2600, 3: 1300, 4: 700},
    "long": 400,            # five characters and more
    "easy": -500,           # JLPT N5 / N4
    "medium": -300,         # JLPT N3
    "frequent": 0,          # other JLPT words, and the 12,000 most frequent words
    "common": 400,          # other words marked as common
    "rare": 2500,           # everything else
    "collides": 1200,       # IPADIC knows another word with this kana spelling
    "misaligned": 600,      # per end that falls inside a word of the plain analysis
    "unknown_run": 2500,    # per character of an unknown run of hiragana beyond two
}
MAX_SHORT_RUN = 12          # the longest part of an unknown hiragana run offered by itself


def kana_cost(wlen, rank, jlpt, flags):
    cost = KANA_COST["len"].get(wlen, KANA_COST["long"])
    if jlpt >= 4:
        cost += KANA_COST["easy"]
    elif jlpt == 3:
        cost += KANA_COST["medium"]
    elif jlpt > 0 or 0 < rank <= 24:
        cost += KANA_COST["frequent"]
    elif rank > 0:
        cost += KANA_COST["common"]
    else:
        cost += KANA_COST["rare"]
    if flags % 2 == 1:
        cost += KANA_COST["collides"]
    return cost


# Kana spellings only repair what plain IPADIC could not read. They may
# replace words like the junk pieces of an unknown kana word (す + がた,
# あ + たま) but never a run of the grammar words every sentence is made of
# (し + たく is not 支度, いっ + て not 一手): those are "solid".
_SOLID_VERBS = frozenset((
    "する いる ある なる いう ゆう いく ゆく くる みる やる できる わかる おく しまう くれる "
    "あげる もらう おもう しれる いける くださる なさる おる ござる いたす まいる いただく "
    "おっしゃる いらっしゃる すぎる ちゃう じゃう てる とく つく とる でる いれる かける "
    "つける あう もつ きく しる よる").split())
_SOLID_ADJECTIVES = frozenset(("ない", "いい", "よい"))
_SOLID_NOUNS = frozenset(("非自立", "代名詞", "数", "接尾", "副詞可能", "特殊", "接続詞的",
                          "動詞非自立的"))
_SOLID_PREFIXES = frozenset(("お", "ご", "御"))
_SOLID_CLASSES = frozenset(("助詞", "助動詞", "記号", "連体詞", "接続詞", "副詞"))


def is_solid(feature, surface, base):
    pos, pos1 = feature.pos, feature.pos1
    if pos in _SOLID_CLASSES:
        return True
    if pos == "動詞":
        return pos1 != "自立" or base in _SOLID_VERBS
    if pos == "形容詞":
        return pos1 != "自立" or base in _SOLID_ADJECTIVES
    if pos == "名詞":
        return pos1 in _SOLID_NOUNS
    if pos == "接頭詞":
        return surface in _SOLID_PREFIXES
    return False


# The kana a spelling may be made of: hiragana, katakana (read as hiragana) and ー.
KANA = frozenset([chr(cp) for cp in range(0x3041, 0x3097)]
                 + [chr(cp) for cp in range(0x30A1, 0x30F7)] + ["ー"])


class Repair:
    """Where kana spellings may go, from the plain analysis of a piece of
    text (positions are characters of the whole text):
      starts[a] = b    a word of the plain analysis spans a..b
      stops            the positions where a word ends
      weak_end[b] = a  that word is weak (kana, not a solid grammar word)
      open             where a kana spelling may start, or end just before:
                       at a word boundary, or inside a weak word
      garbage          the positions in a run of kana IPADIC does not know at all"""

    __slots__ = ("starts", "stops", "weak_end", "open", "garbage")

    def __init__(self):
        self.starts = {}
        self.stops = set()
        self.weak_end = {}
        self.open = set()
        self.garbage = set()


def plan(dic, text, i, j, words):
    """The Repair for the piece text[i..j], or None when the plain analysis
    has no weak word: where it is made of pieces that are not solid grammar
    words, a kana spelling may take their place. `words` is the plain
    analysis as (first character, last character, entry number or None for
    an unknown word)."""
    repair = Repair()
    weak = False
    for a, b, number in words:
        repair.starts[a] = b
        repair.stops.add(b)
        repair.open.add(a)
        surface = text[a:b + 1]
        if not KANA.issuperset(surface):
            continue
        if number is not None:
            feature, base, _, _ = dic.info(number)
            if is_solid(feature, surface, surface if base is None else base):
                continue
        repair.weak_end[b] = a
        repair.open.update(range(a, b + 1))
        if number is None:
            repair.garbage.update(range(a, b + 1))
        weak = True
    repair.open.add(j + 1)
    return repair if weak else None


def _narrow(dic, lo, hi, plen, tail):
    """Among the spellings lo..hi-1, which share their first `plen` bytes,
    the range of those that go on with the bytes `tail`."""
    size = len(tail)
    left, right = lo, hi
    while left < right:
        mid = (left + right) // 2
        if dic.spelling_tail(mid, plen, size) < tail:
            left = mid + 1
        else:
            right = mid
    first, right = left, hi
    while left < right:
        mid = (left + right) // 2
        if dic.spelling_tail(mid, plen, size) <= tail:
            left = mid + 1
        else:
            right = mid
    return first, left


def spellings_at(dic, text, repair, a, j):
    """The kana spellings that may start at character `a` of text[..j]: a list
    of (length in characters, spelling number, extra cost for ends that fall
    inside a word of the plain analysis).

    A spelling is offered when it takes the place of at least one weak word,
    is not just the word IPADIC found itself, and ends where a word may end."""
    found = []
    lo, hi = 0, dic.xkeys_n
    plen = 0                    # bytes of the kana read so far
    covers_weak = False         # a weak word of the plain analysis lies inside a..k
    misaligned = KANA_COST["misaligned"]
    for k in range(a, j + 1):
        c = text[k]
        if c not in KANA:
            break
        started = repair.weak_end.get(k)
        if (started is not None and started >= a) or k in repair.garbage:
            covers_weak = True
        tail = to_hiragana(c).encode("utf-8")
        lo, hi = _narrow(dic, lo, hi, plen, tail)
        if lo >= hi:
            break
        plen += len(tail)
        wlen = k - a + 1
        # the first spelling of the range is the kana read so far when it ends here
        if (wlen >= 2 and covers_weak and dic.spelling_tail(lo, plen, 1) == b"\0"
                and repair.starts.get(a) != k and (k in repair.stops or k + 1 in repair.open)):
            extra = ((0 if a in repair.starts else misaligned)
                     + (0 if k in repair.stops else misaligned))
            found.append((wlen, lo, extra))
    return found
