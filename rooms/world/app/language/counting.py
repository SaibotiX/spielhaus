# rooms/world/app/language/counting.py — a number in a sentence, with the
# counter after it, as one word read as a number (三匹: さんびき, 3 + 匹).
# Carried over from the number part of the section "Names and numbers" of the
# Yomu plugin's yomu/analysis.lua.

from language import grammar
from language import lexicon
from language.choice import Want
from language.readings import number_readings, span_reading, token_reading
from language.text import is_all_kana
from language.words import token_class

_C_SPACES = " \t\n\v\f\r"


def without_brackets(s):
    """The text without what stands in round brackets and the space before
    them (Lua's gsub("%s*%b()", "")); a bracket that is never closed stays."""
    closes, pending = {}, []
    for at, c in enumerate(s):
        if c == "(":
            pending.append(at)
        elif c == ")" and pending:
            closes[pending.pop()] = at
    out, at, opened = [], 0, 0
    while at < len(s):
        # the end of the white space from here on (found once per run of it)
        opened = max(opened, at)
        while opened < len(s) and s[opened] in _C_SPACES:
            opened += 1
        if opened in closes:
            at = closes[opened] + 1
        else:
            out.append(s[at])
            at += 1
    return "".join(out)


class Counting:
    """The part of the analyzer that reads numbers."""

    def number_at(self, ctx, i):
        """A number (with its counter) starting at token i, as a word, or None."""
        toks = ctx.tokens
        if token_class(toks[i]) != "numeral":
            return None
        j = i
        while j < len(toks) - 1 and token_class(toks[j + 1]) == "numeral":
            j += 1
        digits = "".join([t.surface for t in toks[i:j + 1]])
        value = grammar.parse_number(digits)
        counter = toks[j + 1] if j + 1 < len(toks) else None
        counter_gloss = None
        if counter is not None and token_class(counter) in ("counter", "suffix"):
            pick = self.choose_entry([counter.surface], Want(
                "counter", counter.surface, is_all_kana(counter.surface),
                token_reading(ctx, counter)))
            if pick is not None:
                counter_gloss = lexicon.first_gloss(pick.entry, "counter")
            if counter_gloss is not None:
                counter_gloss = without_brackets(counter_gloss.removeprefix("counter for "))
            j += 1
        else:
            counter = None
        w = self.new_word(ctx, i, j, "number", "numeral")
        w.lemma = w.dict_form = w.surface
        w.reading = span_reading(ctx, i, j)
        together = number_readings(ctx, i, j)
        if together is not None:
            w.reading = "".join(together)
            w.token_readings = together
        w.surface_reading = w.reading
        w.value = value
        num = digits if value is None else str(value)
        if counter is None:
            w.short = w.gloss = num
        elif counter_gloss is None:
            w.counter = counter.surface
            w.short = num
            w.gloss = num + " + " + counter.surface + " (counter)"
        else:
            w.counter = counter.surface
            w.short = num + " " + counter_gloss
            w.gloss = num + " + " + counter.surface + ": " + counter_gloss
        w.key = "#/" + w.surface
        w.content = False
        return w
