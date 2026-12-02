# rooms/world/app/language/choice.py — which dictionary entry a word of the
# text means: every entry found for the word is scored by how well its part
# of speech, its reading and its commonness fit, and the best one fills the
# word. Carried over from the section "Choosing a dictionary entry" of the
# Yomu plugin's yomu/analysis.lua.

from language import lexicon
from language.furigana import normalize_reading

GLOSS_CHARS = 56

# The dictionary entry meant by the most common words written in kana.
# JMdict's frequency marks cannot tell: for いる they favour 要る (to need)
# over 居る (to be), for なる 生る (to bear fruit) over 成る (to become).
PREFERRED = {
    "する": "為る", "いる": "居る", "ある": "有る", "なる": "成る", "くる": "来る",
    "いく": "行く", "ゆく": "行く", "いう": "言う", "こと": "事", "もの": "物", "とき": "時",
    "ところ": "所", "ため": "為", "よう": "様", "はず": "筈", "わけ": "訳", "ほう": "方",
    "いけない": "行けない", "いい": "良い", "よい": "良い", "できる": "出来る", "みる": "見る",
    "くれる": "呉れる", "もらう": "貰う", "あげる": "上げる", "おく": "置く", "しまう": "仕舞う",
    "ください": "下さい", "くださる": "下さる", "いただく": "頂く", "まま": "儘", "ほど": "程",
    "ただ": "只", "また": "又", "まだ": "未だ", "やはり": "矢張り", "やっぱり": "矢っ張り",
    "うち": "内", "あと": "後", "みんな": "皆", "だれ": "誰", "なに": "何", "なん": "何",
    "どこ": "何処", "いつ": "何時", "これ": "此れ", "それ": "其れ", "あれ": "彼", "ここ": "此処",
    "そこ": "其処", "あそこ": "彼処", "ちょっと": "一寸", "すぐ": "直ぐ", "とても": "迚も",
    "おもう": "思う", "わかる": "分かる", "ほんとう": "本当", "ほんと": "本当", "たくさん": "沢山",
    "みな": "皆", "きみ": "君", "おれ": "俺", "わたし": "私", "あなた": "貴方", "かれ": "彼",
    "ひと": "人", "とこ": "所", "もと": "元", "つもり": "積もり", "ほか": "他", "やる": "遣る",
    "つく": "付く", "つける": "付ける", "とる": "取る", "でる": "出る", "だす": "出す",
    "かける": "掛ける", "かかる": "掛かる", "はいる": "入る", "いれる": "入れる", "きく": "聞く",
    "もつ": "持つ", "しる": "知る", "あう": "会う", "かえる": "帰る", "すむ": "住む",
    "たつ": "立つ", "よる": "寄る", "とまる": "止まる", "やめる": "止める", "かわる": "変わる",
    "なか": "中", "うえ": "上", "した": "下", "まえ": "前", "いま": "今", "こえ": "声",
    "かお": "顔", "め": "目", "て": "手", "き": "気", "ひ": "日", "こ": "子",
}


class Want:
    """What the text asks of an entry: the word class (`cls`), for a verb its
    conjugation (`conj`, `row`), whether the text is in kana (`kana`), the
    dictionary form in hiragana (`written`), its `reading`, and the spelling
    the tokenizer thinks of (`kanji_hint`)."""

    __slots__ = ("cls", "conj", "row", "kana", "written", "reading", "kanji_hint")

    def __init__(self, cls, written, kana=None, reading=None, kanji_hint=None):
        self.cls = cls
        self.written = written
        self.kana = kana
        self.reading = reading
        self.kanji_hint = kanji_hint
        self.conj = self.row = None


class Found:
    """An entry found for a term: `syn` is True only when the term is a
    reading of the entry (StarDict lists readings and further spellings alike
    as synonyms), `order` is its place among the lookup's hits."""

    __slots__ = ("entry", "order", "syn")

    def __init__(self, entry, order, syn):
        self.entry = entry
        self.order = order
        self.syn = syn


class Pick:
    """The entry chosen for a word: its reading in use, how common it is, its
    score and the other entries that fit about as well. The caller adds the
    word class (`cls`), `fixed` and `lemma` where it has them."""

    __slots__ = ("entry", "reading", "rank", "jlpt", "score", "alternatives", "cls", "fixed",
                 "lemma")

    def __init__(self, entry, reading, rank, jlpt, score):
        self.entry = entry
        self.reading = reading
        self.rank = rank
        self.jlpt = jlpt
        self.score = score
        self.alternatives = self.cls = self.fixed = self.lemma = None


def has_head(e, head):
    return head in e.heads


def has_reading(e, reading):
    """The entry's reading that is `reading` (small kana and katakana apart), or None."""
    want = normalize_reading(reading)
    for r in e.readings:
        if normalize_reading(r) == want:
            return r
    return None


def _first(items):
    return items[0] if items else None


# How well an entry's part of speech fits the class the text asks for: per
# wanted class, the entry's classes in the order they are tried, each with
# its points, and last the points when none of them fits.
_FIT = {
    "adj_i": ((("adj_i", "adj_i_like"), 40), (("expression",), 5), -30),
    "noun": ((("noun",), 40), (("pronoun", "adj_na", "suffix", "counter", "numeral"), 30),
             (("adverb",), 15), (("expression",), 10), (("verb", "adj_i"), -25), 0),
    "adj_na": ((("adj_na",), 40), (("noun",), 30), (("adverb",), 15), -20),
    "pronoun": ((("pronoun",), 40), (("noun",), 25), -10),
    "suffix": ((("suffix", "counter"), 40), (("noun",), 20), -10),
    "prefix": ((("prefix",), 40), (("noun", "adj_na"), 10), -10),
    "adverb": ((("adverb",), 40), (("noun", "adj_na"), 20),
               (("expression", "conjunction", "interjection"), 10), -20),
    "prenoun": ((("prenoun",), 40), (("adj_na", "noun", "expression"), 15), -10),
    "conjunction": ((("conjunction",), 40), (("adverb", "expression"), 20), -10),
    "interjection": ((("interjection",), 40), (("expression", "adverb"), 15), -5),
    "particle": ((("particle",), 40), (("conjunction",), 15), -20),
    "aux": ((("aux", "copula"), 40), (("verb", "adj_i", "suffix"), 15), -10),
}
_FIT["formal_noun"] = _FIT["noun"]
_FIT["counter"] = _FIT["suffix"]


def class_fit(want, e):
    c = e.classes
    if want.cls == "verb":
        if "verb" in c:
            s = 30
            if want.conj and e.conj:
                if want.conj in e.conj:
                    s += 10
                    if want.row and e.godan:
                        s += 5 if want.row in e.godan else -10
                else:
                    s -= 12
            return s
        return 5 if "expression" in c else -30
    rules = _FIT.get(want.cls)
    if rules is None:
        return 10 if "expression" in c else 0
    for classes, points in rules[:-1]:
        if any(name in c for name in classes):
            return points
    return rules[-1]


# The dictionary class that names the senses to show for a word class.
SENSE_CLASS = {"verb": "verb", "adj_i": "adj_i", "adj_na": "adj_na", "noun": "noun",
               "formal_noun": "noun", "adverb": "adverb", "pronoun": "pronoun",
               "prenoun": "prenoun", "conjunction": "conjunction",
               "interjection": "interjection", "suffix": "suffix", "counter": "counter",
               "prefix": "prefix", "particle": "particle", "aux": "aux", "numeral": "numeral"}


def lua_sort(items, before):
    """Sorts a list in place exactly as Lua 5.1's table.sort does (its
    quicksort, which is not stable): where the original sorts entries of
    equal score, the port must leave them in the same order."""
    def sort(lo, up):
        while lo < up:
            if before(items[up], items[lo]):
                items[lo], items[up] = items[up], items[lo]
            if up - lo == 1:
                break
            i = (lo + up) // 2
            if before(items[i], items[lo]):
                items[i], items[lo] = items[lo], items[i]
            elif before(items[up], items[i]):
                items[i], items[up] = items[up], items[i]
            if up - lo == 2:
                break
            pivot = items[i]
            items[i], items[up - 1] = items[up - 1], items[i]
            i, j = lo, up - 1
            while True:
                i += 1
                while before(items[i], pivot):
                    i += 1
                j -= 1
                while before(pivot, items[j]):
                    j -= 1
                if j < i:
                    break
                items[i], items[j] = items[j], items[i]
            items[up - 1], items[i] = items[i], items[up - 1]
            # the smaller half by a call, the larger one in this loop
            if i - lo < up - i:
                sort(lo, i - 1)
                lo = i + 1
            else:
                sort(i + 1, up)
                up = i - 1
    sort(0, len(items) - 1)


class Choice:
    """The part of the analyzer that chooses entries."""

    def has_meanings(self):
        return self.lexicon is not None and self.lexicon.has("vocab")

    def score_entry(self, e, cand, want):
        """Scores an entry for a word: (score, reading in use, rank, JLPT level)."""
        s = class_fit(want, e)
        reading_in_use = None
        if want.kana:
            reading_in_use = has_reading(e, want.written)
            if reading_in_use is None:
                reading_in_use = _first(e.readings)
            if e.kana_only:
                s += 14
            elif e.usually_kana:
                s += 12
            if not cand.syn:
                s += 10     # spelled exactly like the entry (loanwords in katakana)
            if want.kanji_hint and has_head(e, want.kanji_hint):
                s += 10
            preferred = PREFERRED.get(want.written)
            if preferred and has_head(e, preferred):
                s += 30
        else:
            if want.reading is not None:
                reading_in_use = has_reading(e, want.reading)
                if reading_in_use is not None:
                    s += 25
                elif e.readings:
                    s -= 8
            if not cand.syn:
                s += 6
        # A word of the JLPT lists is an everyday word whatever its frequency
        # in newspapers (and JMdict's frequency of a kana word is not
        # reliable: 生る "to bear fruit" outranks 成る "to become").
        rank, jlpt = self.lexicon.word_level(e, reading_in_use)
        # the sums below are written as the original computes them: the same
        # floating point steps give the same score, and so the same choice
        s = s + (60 - min(rank, 60)) * 0.3
        if jlpt > 0:
            s = s + 4 + jlpt * 6
        if e.rare:
            s = s - 20
        if e.marked:
            s = s - 15
        return s - 0.01 * (cand.order or 0), reading_in_use, rank, jlpt

    def choose_entry(self, terms, want, accept=None):
        """The best vocabulary entry among those found for `terms` (spellings
        or readings): a Pick, or None. `accept(e, cand)` may reject
        candidates (cand is a Found)."""
        if not self.has_meanings():
            return None
        best = None
        scored, seen = [], set()
        for term in terms:
            for hit in self.lexicon.entries("vocab", term):
                e = hit.entry
                cand = Found(e, hit.order, bool(hit.syn) and not has_head(e, term))
                if id(e) not in seen and (accept is None or accept(e, cand)):
                    seen.add(id(e))
                    score, reading, rank, jlpt = self.score_entry(e, cand, want)
                    item = Pick(e, reading, rank, jlpt, score)
                    scored.append(item)
                    if best is None or score > best.score:
                        best = item
        if best is None:
            return None
        # other entries that fit about as well (homophones written in kana)
        lua_sort(scored, lambda a, b: a.score > b.score)
        alternatives = [item.entry for item in scored
                        if item is not best and item.score >= best.score - 8][:2]
        best.alternatives = alternatives or None
        return best


def apply_entry(w, pick, cls=None):
    """Fills a word from a chosen entry."""
    e = pick.entry
    w.entry = e
    w.alternatives = pick.alternatives
    w.rank = 99 if pick.rank is None else pick.rank
    w.jlpt = 0 if pick.jlpt is None else pick.jlpt
    first_reading = _first(e.readings)
    w.reading = first_reading if pick.reading is None else pick.reading
    # an entry without any reading goes by its headword
    shown_reading = e.word if w.reading is None else w.reading
    # the spelling to show: kana for words normally written in kana (それ, not 其れ)
    if e.kana_only or e.usually_kana_first:
        w.dict_form = shown_reading
        w.kanji_form = _first(e.heads)
    elif e.heads:
        w.dict_form = e.heads[0]
    else:
        w.dict_form = e.word if first_reading is None else first_reading
    sense_class = SENSE_CLASS.get(cls or w.cls)
    w.gloss = lexicon.gloss(e, GLOSS_CHARS, 3, sense_class)
    w.short = lexicon.first_gloss(e, sense_class)
    w.brief = lexicon.brief_gloss(e, sense_class)
    w.key = (e.heads[0] if e.heads else "") + "/" + shown_reading
