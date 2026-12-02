# rooms/world/app/language/readings.py — how the words of a sentence are
# read: the book's own furigana first, else the tokenizer's reading; the
# reading of a stretch of tokens, of a number with its counter, and of a
# token's dictionary form. Carried over from the section "Readings" of the
# Yomu plugin's yomu/analysis.lua.
#
# `ctx` is the sentence being analysed (analysis.Sentence): its text, its
# tokens and the book's furigana per character (furigana.reading_groups).
# A token remembers what was worked out for it: final_reading (False when it
# has none), from_book and base_reading (False when it has none).

from language import grammar
from language.numerals import Part
from language.text import char_type, is_all_kana, to_hiragana


def book_reading(ctx, first, last):
    """The reading of characters first..last when the book's furigana cover
    every kanji in that stretch (kana read as themselves); None otherwise."""
    group = ctx.group
    if group is None:
        return None
    parts, found = [], False
    k = first
    while k <= last:
        g = group[k]
        if g is not None:
            if g.first < first or g.last > last:
                return None
            parts.append(g.rt)
            found = True
            k = g.last + 1
        else:
            c = ctx.text[k]
            if char_type(c) not in ("hira", "kata"):
                return None
            parts.append(to_hiragana(c))
            k += 1
    return "".join(parts) if found else None


def token_reading(ctx, t):
    """The reading of a token as written: the book's, else the tokenizer's."""
    if t.final_reading is None:
        reading = book_reading(ctx, t.start, t.start + t.len - 1)
        if reading is None:
            reading = t.reading
        t.final_reading = False if reading is None else reading
        t.from_book = reading is not None and reading != t.reading and ctx.group is not None
    return None if t.final_reading is False else t.final_reading


def span_reading(ctx, i, j):
    """The reading of tokens i..j as written, or None if a part of it is unknown."""
    toks = ctx.tokens
    whole = book_reading(ctx, toks[i].start, toks[j].start + toks[j].len - 1)
    if whole is not None:
        return whole
    parts = []
    for t in toks[i:j + 1]:
        r = token_reading(ctx, t)
        if r is None:
            if not is_all_kana(t.surface):
                return None
            r = to_hiragana(t.surface)
        parts.append(r)
    return "".join(parts)


def number_readings(ctx, i, j):
    """The readings of tokens i..j when they are a number with what follows
    it (a counter, usually), read together: いち + ほん is いっぽん. One
    reading per token, or None when the tokens are not that, a reading is
    unknown, the book prints its own, or nothing changes."""
    toks = ctx.tokens
    if j <= i or toks[i].pos1 != "数":
        return None
    if book_reading(ctx, toks[i].start, toks[j].start + toks[j].len - 1) is not None:
        return None
    parts = []
    for t in toks[i:j + 1]:
        r = token_reading(ctx, t)
        if r is None:
            return None
        parts.append(Part(t.surface, to_hiragana(r), bool(t.from_book)))
    readings, changed = grammar.number_readings(parts)
    return readings if readings is not None and changed else None


class Readings:
    """The part of the analyzer that reads dictionary forms."""

    def base_reading(self, ctx, t):
        """The reading of the dictionary form of a token (書い → かく, 来 →
        くる). The stem keeps the reading it has in the text, so the book's
        furigana carry over to the dictionary form (開い with ひら printed
        above it → ひらく)."""
        if t.base_reading is None:
            t.base_reading = self._base_reading(ctx, t)
            if t.base_reading is None:
                t.base_reading = False
        return None if t.base_reading is False else t.base_reading

    def _base_reading(self, ctx, t):
        reading = token_reading(ctx, t)
        if t.base == t.surface:
            return reading
        if is_all_kana(t.base):
            return to_hiragana(t.base)
        k = 0
        while k < len(t.surface) and k < len(t.base) and t.surface[k] == t.base[k]:
            k += 1
        tail_s = to_hiragana(t.surface[k:])
        tail_b = to_hiragana(t.base[k:])
        candidate = None
        if reading is not None and (tail_s == "" or (is_all_kana(tail_s)
                                                    and reading.endswith(tail_s))):
            candidate = reading[:len(reading) - len(tail_s)] + tail_b
        # the tokenizer's own entries for the dictionary form know irregular
        # stems (来 is こ, き or く)
        first = None
        for e in self.tokenizer.exact(t.base):
            if e.ctype == t.ctype and e.cform == "基本形":
                if e.reading == candidate:
                    first = candidate
                    break
                if first is None:
                    first = e.reading
        if t.from_book and candidate is not None:
            return candidate    # the book knows better than the dictionary
        return candidate if first is None else first
