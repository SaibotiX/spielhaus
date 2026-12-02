# rooms/world/app/language/compounds.py — words made of several tokens: what
# the dictionary lists as one entry is one word (手に入れる, 十円玉,
# あっという間に), wherever the tokenizer cut it. Carried over from the
# section "Words made of several tokens" of the Yomu plugin's
# yomu/analysis.lua.

from language.choice import Want, apply_entry, has_reading
from language.readings import number_readings, span_reading
from language.text import has_kanji, is_all_kana, is_kanji, to_hiragana
from language.words import conj_of, is_punct, is_solid, token_class

MAX_SPAN = 6        # tokens in one dictionary entry

_QUESTION_WORDS = frozenset(("何", "誰", "なに", "なん", "だれ", "どこ", "いつ", "どれ", "どちら",
                             "どっち", "なぜ", "いくら", "いくつ", "どう"))
_ADVERB_PARTICLES = frozenset(("に", "と", "も", "で"))
# What an entry that does not inflect may be besides a verb or an adjective.
_PLAIN_CLASSES = ("noun", "adj_na", "adverb", "expression", "pronoun", "suffix", "counter",
                  "conjunction", "interjection", "prenoun")


def _any(classes, *names):
    return any(name in classes for name in names)


def kanji_fit(text, e):
    """Do the kanji of `text` all appear, in order, in one spelling of the entry?"""
    kanji = [c for c in text if is_kanji(c)]
    if not kanji:
        return True
    for head in e.heads:
        at = 0
        for k in kanji:
            at = head.find(k, at) + 1
            if at == 0:
                break
        else:
            return True
    return False


def span_shape(toks, i, j):
    """May tokens i..j be one dictionary word, going by their classes alone?
    False, True, "negative" (a negation fixed in the expression) or "adverb"."""
    first, last = toks[i], toks[j]
    fc, lc = token_class(first), token_class(last)
    if fc in ("particle", "aux", "symbol"):
        return False
    if fc == "numeral":
        # a word made with a number (一度, 十円玉) takes the whole number and
        # something after it, never a part of 四十二
        k = i
        while k + 1 < len(toks) and token_class(toks[k + 1]) == "numeral":
            k += 1
        if j <= k:
            return False
    if lc == "symbol":
        return False
    if lc == "aux":
        # only a negation fixed in the expression (間違いなし, 仕方がない)
        return "negative" if last.ctype == "特殊・ナイ" else False
    if lc == "particle" and has_kanji(last.surface):
        return True
    if lc == "particle":
        # 何か, 誰も; 本当に, 一緒に: adverbs and the like
        if j != i + 1:
            return False
        if first.surface in _QUESTION_WORDS:
            return "adverb" if last.surface in ("か", "も", "でも") else False
        if fc in ("noun", "adj_na", "adverb") and last.surface in _ADVERB_PARTICLES:
            return "adverb"
        return False
    return True


class Compounds:
    """The part of the analyzer that finds dictionary words of several tokens."""

    def lookup_span(self, ctx, i, j, shape):
        """The dictionary word that tokens i..j make up, if any: a Pick with
        its word class (`cls`), and `fixed` when the form is part of the entry."""
        toks = ctx.tokens
        last = toks[j]
        lc = token_class(last)
        head = "".join([t.surface for t in toks[i:j]])
        written = head + last.surface
        written_base = head + last.base
        kana = is_all_kana(written)
        all_solid = all(is_solid(t) for t in toks[i:j + 1])
        want = Want(None, to_hiragana(written_base), kana)
        if shape == "adverb":
            want.cls = "adverb"
        elif lc == "verb":
            want.cls = "verb"
            want.conj, want.row = conj_of(last)
        elif lc == "adj_i" or shape == "negative":
            want.cls = "adj_i"
        else:
            want.cls = "noun"
        inflects = want.cls in ("verb", "adj_i")
        lex = self.lexicon

        def accept(e, cand):
            c = e.classes
            # an inflecting end needs an inflecting entry, and the other way round
            if inflects:
                if not _any(c, "verb", "adj_i", "adj_i_like", "expression", "aux"):
                    return False
            elif shape == "adverb":
                if not _any(c, "adverb", "conjunction", "expression", "pronoun", "noun"):
                    return False
            elif _any(c, "verb", "adj_i") and not _any(c, *_PLAIN_CLASSES):
                return False
            if kana:
                # kana text read as a word: only everyday words (anything, if
                # it is long enough not to be a coincidence), and never a
                # stretch of plain grammar
                rank = lex.word_level(e, has_reading(e, want.written))[0]
                if not (e.kana_only or e.usually_kana or rank < 99 or len(written) >= 5):
                    return False
                if all_solid and not (e.functional
                                      or _any(c, "expression", "conjunction", "adverb")):
                    return False
                if shape == "adverb" and not _any(c, "adverb", "conjunction", "expression"):
                    return False
                return True
            if cand.syn:
                return False    # text with kanji must match a spelling
            if shape == "adverb":
                # 本当に: only when the dictionary has it as a word of its own
                return _any(c, "adverb", "conjunction", "expression")
            return True

        terms = [written_base]
        if written != written_base and not inflects:
            terms.append(written)
        if want.cls == "noun" and written != written_base:
            terms = [written, written_base]
        if kana:
            h = to_hiragana(written_base)
            if h != written_base:
                terms.append(h)
        pick = self.choose_entry(terms, want, accept)
        if pick is None and inflects and written != written_base:
            pick = self._fixed_expression(written, kana)
            if pick is not None:
                return pick
        if pick is None and lc == "verb" and last.cform == "連用形" and shape is True:
            pick = self._stem_noun(ctx, i, j, written, kana)
            if pick is not None:
                return pick
        if pick is None and not kana:
            pick = self._mixed_spelling(ctx, i, j, written_base, want, inflects)
        if pick is None:
            return None
        pick.cls = want.cls
        return pick

    def _fixed_expression(self, written, kana):
        """An expression the dictionary lists in this very form (ござんす, すみません)."""
        def accept(e, cand):
            c = e.classes
            if not _any(c, "expression", "interjection", "adverb", "conjunction", "aux",
                        "copula"):
                return False
            if _any(c, "verb", "adj_i"):
                return False
            return kana or not cand.syn

        pick = self.choose_entry([written], Want("expression", to_hiragana(written), kana),
                                 accept)
        if pick is not None:
            pick.cls, pick.fixed = "expression", True
        return pick

    def _stem_noun(self, ctx, i, j, written, kana):
        """A noun made from a verb stem (大いそぎ = 大急ぎ, 立ち読み)."""
        lex = self.lexicon
        reading = span_reading(ctx, i, j)
        noun = Want("noun", to_hiragana(written), kana, reading)

        def accept(e, cand):
            if not _any(e.classes, "noun", "adj_na"):
                return False
            if kana:
                return e.usually_kana or lex.word_level(e)[0] < 99
            return not cand.syn

        def accept_by_reading(e, cand):
            return (_any(e.classes, "noun", "adj_na") and cand.syn
                    and has_reading(e, reading) is not None and kanji_fit(written, e)
                    and has_kanji("".join(e.heads)))

        pick = self.choose_entry([written], noun, accept)
        if pick is None and not kana and reading is not None:
            pick = self.choose_entry([reading], noun, accept_by_reading)
        if pick is not None:
            pick.cls, pick.fixed = "noun", True
        return pick

    def _mixed_spelling(self, ctx, i, j, written_base, want, inflects):
        """A mixed spelling (大いそぎ for 大急ぎ, 型ぬき for 型抜き): by reading."""
        # an unknown reading of the head counts as no kana at all, as in the original
        head_reading = span_reading(ctx, i, j - 1) if i < j else None
        last_reading = self.base_reading(ctx, ctx.tokens[j])
        if last_reading is None:
            return None
        reading = (head_reading or "") + last_reading
        want.reading = reading

        def accept(e, cand):
            if not cand.syn and not e.kana_only:
                return False
            c = e.classes
            if inflects and not _any(c, "verb", "adj_i", "adj_i_like", "expression"):
                return False
            if (not inflects and _any(c, "verb", "adj_i")
                    and not _any(c, "noun", "adj_na", "adverb", "expression")):
                return False
            if has_reading(e, reading) is None:
                return False
            return kanji_fit(written_base, e) and has_kanji("".join(e.heads))

        return self.choose_entry([reading], want, accept)

    def compound_at(self, ctx, i):
        """The longest dictionary word starting at token i (two tokens or
        more), as a word; None when there is none."""
        if not self.has_meanings():
            return None
        toks = ctx.tokens
        maxj = i
        while (maxj < len(toks) - 1 and maxj - i + 1 < MAX_SPAN
               and not is_punct(toks[maxj + 1])):
            maxj += 1
        for j in range(maxj, i, -1):
            shape = span_shape(toks, i, j)
            pick = self.lookup_span(ctx, i, j, shape) if shape else None
            if pick is None:
                continue
            w = self.new_word(ctx, i, j, "word", pick.cls)
            last = toks[j]
            w.lemma = ("".join([t.surface for t in toks[i:j]])
                       + (last.surface if pick.fixed else last.base))
            apply_entry(w, pick, pick.cls)
            w.content = not pick.entry.functional
            w.compound = True
            # 三階【さんがい】: the reading a number has there, part by part
            # (not for 二十歳【はたち】, which the dictionary reads its own way)
            together = number_readings(ctx, i, j)
            if together is not None and "".join(together) == w.reading:
                w.token_readings = together
            w.fixed = pick.fixed    # no endings to attach: the form is part of the entry
            if pick.cls == "expression":
                w.cls = "expression"
            return w
        return None
