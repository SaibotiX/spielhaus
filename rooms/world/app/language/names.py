# rooms/world/app/language/names.py — names in a sentence: people, places
# and other names come from the name dictionaries, and may span several
# tokens (a given name the tokenizer cut in two, a family name and a given
# name written together). Carried over from the name part of the section
# "Names and numbers" of the Yomu plugin's yomu/analysis.lua.

import re

from language import lexicon
from language.choice import Want, apply_entry, has_reading
from language.readings import book_reading, span_reading, token_reading
from language.text import is_all_kanji
from language.words import is_punct, token_class

MAX_NAME_SPAN = 3

# What a name dictionary calls the kind of a name -> the kind shown.
_NAME_KIND = (("surname", "family name"), ("given name", "given name"), ("forename", "given name"),
              ("Place", "place"), ("station", "station"), ("Company", "company"),
              ("Organization", "organization"), ("Product", "product"), ("Work of", "title"),
              ("person", "person"))
_PREFERRED_KINDS = {"人名": ("given name", "family name", "person"), "地域": ("place", "station"),
                    "組織": ("company", "organization")}
# The original looks for a byte of the main block of ideographs before it
# looks closer: a token of 々 or 〇 alone is never part of a name.
_MAIN_BLOCK = re.compile("[䀀-鿿]")


def name_kind(e):
    kind = e.name_type
    if kind is None and e.senses and e.senses[0].pos:
        kind = e.senses[0].pos[0]
    for marker, shown in _NAME_KIND:
        if marker in (kind or ""):
            return shown
    return "name"


def apply_name(w, e, reading):
    """Fills a word from a name entry."""
    w.entry = e
    w.dict_form = w.surface
    w.reading = has_reading(e, reading) if reading is not None else None
    if w.reading is None:
        w.reading = e.readings[0] if e.readings else reading
    name = lexicon.first_gloss(e)
    if name is None:
        name = w.surface
    w.short = name
    w.gloss = name + " (" + name_kind(e) + ")"
    w.key = "N/" + w.surface


def _nameable(t):
    if is_punct(t) or not _MAIN_BLOCK.search(t.surface):
        return False
    return ((token_class(t) in ("name", "noun", "suffix", "prefix") or not t.known)
            and is_all_kanji(t.surface))


def _unlisted(w, surface, reading):
    """A name no dictionary lists."""
    w.dict_form, w.reading = surface, reading
    w.gloss, w.short, w.key = "(name)", "(name)", "N/" + surface


class Names:
    """The part of the analyzer that finds names."""

    def choose_name(self, surface, reading, prefer):
        """A name entry for a spelling, the one read as `reading` if there is
        one: (entry, whether its reading matched), or (None, False). `prefer`
        is the kind IPADIC takes the name for (人名, 地域, 組織)."""
        lex = self.lexicon
        if lex is None or not lex.has("names"):
            return None, False
        best, best_score = None, None
        for cand in lex.entries("names", surface):
            e = cand.entry
            # summed as the original sums it: the same steps, the same score
            s = -0.01 * cand.order
            if reading is not None and has_reading(e, reading) is not None:
                s = s + 50
            if not cand.syn:
                s = s + 5
            if name_kind(e) in _PREFERRED_KINDS.get(prefer, ()):
                s = s + 10
            if best is None or s > best_score:
                best, best_score = e, s
        if best is None:
            return None, False
        return best, best_score >= 40

    def name_at(self, ctx, i):
        """A name starting at token i, as a word, or None."""
        toks = ctx.tokens
        t = toks[i]
        lex = self.lexicon
        is_name = token_class(t) == "name"
        if lex is None or not lex.has("names"):
            if not is_name:
                return None
            w = self.new_word(ctx, i, i, "name", "name")
            w.lemma = t.surface
            _unlisted(w, t.surface, token_reading(ctx, t))
            w.content = True
            return w
        # several tokens: only with evidence (the book's reading, or all of them names)
        if _nameable(t):
            maxj = i
            while (maxj < len(toks) - 1 and maxj - i + 1 < MAX_NAME_SPAN
                   and _nameable(toks[maxj + 1])):
                maxj += 1
            for j in range(maxj, i, -1):
                surface = "".join([x.surface for x in toks[i:j + 1]])
                all_names = all(token_class(x) == "name" for x in toks[i:j + 1])
                book = book_reading(ctx, t.start, toks[j].start + toks[j].len - 1)
                if book is None and not all_names:
                    continue
                reading = span_reading(ctx, i, j) if book is None else book
                e, read_match = self.choose_name(surface, reading, t.pos2)
                if e is not None and (read_match or (all_names and book is None)):
                    w = self.new_word(ctx, i, j, "name", "name")
                    w.lemma = surface
                    apply_name(w, e, reading)
                    w.content = True
                    return w
        if not is_name:
            return None
        # one token the tokenizer calls a name: a common word of that spelling
        # (昭和, 東京) is in the vocabulary, a person is in the name dictionary
        reading = token_reading(ctx, t)
        w = self.new_word(ctx, i, i, "name", "name")
        w.lemma = t.surface
        w.content = True
        vocab = self.choose_entry([t.surface], Want("noun", t.surface, None, reading),
                                  lambda e, cand: not cand.syn)
        e, _ = self.choose_name(t.surface, reading, t.pos2)
        if vocab is not None and (t.pos2 != "人名" or e is None) and (vocab.rank < 99 or e is None):
            w.kind, w.cls = "word", "noun"
            apply_entry(w, vocab, "noun")
        elif e is not None:
            apply_name(w, e, reading)
        else:
            _unlisted(w, t.surface, reading)
        return w
