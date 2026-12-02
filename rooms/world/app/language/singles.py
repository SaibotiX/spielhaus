# rooms/world/app/language/singles.py — one token as a word: a particle with
# what it does, an auxiliary, a formal noun, or a content word with the
# dictionary entry that fits it. Carried over from the section "Single
# tokens" of the Yomu plugin's yomu/analysis.lua.

import re

from language import grammar
from language import lexicon
from language.choice import GLOSS_CHARS, Want, apply_entry, has_reading
from language.compounds import kanji_fit
from language.names import apply_name
from language.readings import token_reading
from language.text import has_kanji, is_all_kana, is_all_katakana, is_kanji, to_hiragana
from language.words import conj_of, is_punct, token_class

# 読める → 読む: the godan verb a potential form belongs to, and its row.
_POTENTIAL = {"える": "う", "ける": "く", "げる": "ぐ", "せる": "す", "てる": "つ", "ねる": "ぬ",
              "べる": "ぶ", "める": "む", "れる": "る"}
_POTENTIAL_ROW = {"う": "u", "く": "ku", "ぐ": "gu", "す": "su", "つ": "tsu", "ぬ": "nu",
                  "ぶ": "bu", "む": "mu", "る": "ru"}

_STUTTER_AFTER = frozenset("、…‥ー-―")
_POLITE_PREFIXES = ("お", "ご", "御")

# What follows a name.
NAME_SUFFIXES = {
    "さん": "-san (Mr / Ms)", "ちゃん": "-chan (fond, for children and friends)",
    "くん": "-kun (boys, juniors)", "君": "-kun (boys, juniors)",
    "さま": "-sama (very polite)", "様": "-sama (very polite)", "氏": "Mr / Ms (formal)",
    "たち": "(plural: … and the others)", "達": "(plural: … and the others)", "ら": "(plural)",
    "殿": "-dono (formal, old)", "先生": "teacher, doctor (as a title)",
    "先輩": "senior (as a title)",
}
_BEFORE_BRACKET = re.compile(r"(.*?)[ \t\n\v\f\r]*\(", re.DOTALL)
_FIRST_ITEM = re.compile("[^;,]+")

_ATTRIBUTIVE = grammar.Particle(
    "joins a な-adjective (or の / よう / みたい) to the noun it describes", "describes →")
_EXPLAINING = grammar.Particle(
    "の / ん (+ だ / です): explains, or asks for an explanation: \"it is that …\"",
    "(explaining)")


def _cut_bytes(s, first, last=None):
    """The text without its first `first` bytes of UTF-8 (and, with `last`,
    without its last `last` bytes): the original cuts readings by bytes,
    three for one kana. A character cut in two becomes U+FFFD, which no
    dictionary lists, as the original's broken text matches nothing."""
    data = s.encode("utf-8", "surrogatepass")
    return data[first:max(first, len(data) - (last or 0))].decode("utf-8", "replace")


def is_stutter(ctx, i):
    """A stammered start (い、いくら): one or two kana, a pause, and the same
    kana again."""
    toks = ctx.tokens
    if i + 2 >= len(toks):
        return False
    t, pause, nxt = toks[i], toks[i + 1], toks[i + 2]
    if t.len > 2 or not is_all_kana(t.surface):
        return False
    if pause.surface[:1] not in _STUTTER_AFTER:
        return False
    return nxt.surface.startswith(t.surface) and nxt.len > t.len


class Singles:
    """The part of the analyzer that makes a word of one token."""

    def lookup_token(self, ctx, t, cls):
        """The vocabulary entry for one content token: (Pick or None, whether
        it is the godan verb of a potential form)."""
        kana = is_all_kana(t.base)
        want = Want(cls, to_hiragana(t.base), kana,
                    None if kana else self.base_reading(ctx, t), t.kanji)
        if cls == "verb":
            want.conj, want.row = conj_of(t)
        terms = [t.base]
        if kana and want.written != t.base:
            terms.append(want.written)
        # text with kanji matches a spelling; kana text may match a reading
        pick = self.choose_entry(terms, want, lambda e, cand: kana or not cand.syn)
        reading = want.reading
        if pick is None and not kana and reading is not None:
            # a spelling the dictionary does not list (向う for 向かう): by its reading
            pick = self.choose_entry([reading], want, lambda e, cand: (
                cand.syn and has_reading(e, reading) is not None
                and has_kanji("".join(e.heads)) and kanji_fit(t.base, e)))
        if pick is None and cls == "adverb" and t.len >= 3 and t.base[-1:] in ("と", "に"):
            # 漠然と, 軽々と: the dictionary lists the word without its と / に
            stem = t.base[:-1]
            stem_kana = is_all_kana(stem)
            adverb = Want("adverb", to_hiragana(stem), stem_kana,
                          None if reading is None else _cut_bytes(reading, 0, 3))
            pick = self.choose_entry([stem], adverb, lambda e, cand: stem_kana or not cand.syn)
        potential = False
        if (cls == "verb" and t.ctype and t.ctype.startswith("一段")
                and (pick is None or "verb" not in pick.entry.classes)):
            # a potential form the dictionary does not list: 動ける → 動く
            ending = _POTENTIAL.get(t.base[-2:]) if len(t.base) >= 2 else None
            if ending:
                godan = t.base[:-2] + ending
                verb = Want("verb", to_hiragana(godan), is_all_kana(godan))
                verb.conj, verb.row = "v5", _POTENTIAL_ROW[ending]
                if not verb.kana and reading is not None:
                    verb.reading = reading[:-2] + ending
                found = self.choose_entry([godan], verb, lambda e, cand: (
                    "verb" in e.classes and e.conj and "v5" in e.conj
                    and (verb.kana or not cand.syn)))
                if found is not None:
                    pick, potential = found, True
                    pick.lemma = godan
        return pick, potential

    def single_at(self, ctx, i, prev):
        """Token i as a word. `prev` is the word before it (or None)."""
        toks = ctx.tokens
        t = toks[i]
        cls = token_class(t)
        reading = token_reading(ctx, t)
        if cls == "aux" and t.ctype == "特殊・ダ" and t.cform == "体言接続":
            # な between a な-adjective and its noun
            w = self.new_word(ctx, i, i, "particle", "particle")
            w.lemma = w.dict_form = "な"
            w.particle = _ATTRIBUTIVE
            w.gloss, w.short = w.particle.gloss, w.particle.role
            w.attributive = True
            w.key = "P/な"
            return w
        if (cls == "suffix" and t.surface in NAME_SUFFIXES and prev is not None
                and (prev.kind == "name" or prev.cls in ("pronoun", "noun"))):
            w = self.new_word(ctx, i, i, "word", "suffix")
            w.lemma = w.dict_form = t.surface
            w.reading = reading
            w.gloss = NAME_SUFFIXES[t.surface]
            before = _BEFORE_BRACKET.match(w.gloss)
            w.short = before.group(1) if before and before.group(1) != "" else w.gloss
            w.key = "S/" + t.surface
            w.content = False
            return w
        if cls == "particle":
            return self._particle(ctx, i, prev)
        if cls in ("symbol", "other"):
            w = self.new_word(ctx, i, i, "other", "symbol")
            w.lemma = t.surface
            return w
        if is_stutter(ctx, i):
            w = self.new_word(ctx, i, i, "other", "interjection")
            w.lemma, w.stutter = t.surface, True
            w.gloss, w.short = "(stammering)", "…"
            return w
        if cls == "formal_noun":
            return self._formal_noun(ctx, i, reading)
        if cls == "aux":
            w = self.new_word(ctx, i, i, "aux", "aux")
            w.lemma = w.dict_form = t.base
            pick = self.choose_entry([t.base], Want("aux", t.base, True))
            if pick is not None:
                w.entry = pick.entry
                w.gloss = lexicon.gloss(pick.entry, GLOSS_CHARS, 2, "aux")
                w.short = lexicon.first_gloss(pick.entry, "aux")
            w.key = "A/" + t.base
            return w
        return self._content_word(ctx, i, cls, reading)

    def _particle(self, ctx, i, prev):
        t = ctx.tokens[i]
        w = self.new_word(ctx, i, i, "particle", "particle")
        info = grammar.particle(t.surface, t.pos1, t.pos2)
        if t.surface == "と" and prev is not None and prev.cls == "adverb":
            info = grammar.PARTICLES["と/副詞化"]     # にこりと, ゆっくりと
        elif (t.surface == "で" and t.pos1 == "接続助詞" and prev is not None
                and prev.kind != "particle" and prev.cls not in ("verb", "adj_i")):
            info = grammar.PARTICLES["で/格助詞"]     # after a noun the tokenizer took for a verb
        w.lemma = w.dict_form = t.surface
        w.particle = info
        if info is not None:
            w.gloss, w.short = info.gloss, info.role
        else:
            pick = self.choose_entry([t.surface], Want("particle", t.surface, True))
            if pick is not None:
                w.entry = pick.entry
                w.gloss = lexicon.gloss(pick.entry, GLOSS_CHARS, 2, "particle")
                w.short = lexicon.first_gloss(pick.entry, "particle")
        w.key = "P/" + t.surface
        return w

    def _formal_noun(self, ctx, i, reading):
        toks = ctx.tokens
        t = toks[i]
        if t.surface in ("の", "ん"):
            # の / ん before だ / です, or at the end: the speaker explains, or asks
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if (nxt is None or is_punct(nxt)
                    or (nxt.pos == "助動詞" and nxt.ctype in ("特殊・ダ", "特殊・デス")
                        and nxt.cform != "体言接続")
                    or (nxt.pos == "助詞" and (nxt.pos1 == "終助詞"
                                             or nxt.surface in ("か", "ね", "よ")))):
                w = self.new_word(ctx, i, i, "particle", "particle")
                w.lemma = w.dict_form = t.surface
                w.particle = _EXPLAINING
                w.gloss, w.short = w.particle.gloss, w.particle.role
                w.explaining = True
                w.key = "P/のだ"
                return w
        w = self.new_word(ctx, i, i, "word", "noun")
        w.lemma = w.dict_form = t.surface
        w.reading = reading
        w.formal = True
        meaning = grammar.FORMAL_NOUNS.get(t.surface)
        if meaning:
            first = _FIRST_ITEM.match(meaning)
            w.gloss, w.short = meaning, first.group() if first else meaning
        else:
            pick, _ = self.lookup_token(ctx, t, "noun")
            if pick is not None:
                apply_entry(w, pick, "noun")
        if w.key is None:
            w.key = "F/" + t.surface
        w.content = False
        return w

    def _content_word(self, ctx, i, cls, reading):
        t = ctx.tokens[i]
        if not t.known:
            # not in the tokenizer's dictionary: a loanword, a name, a sound
            cls = "noun"
        w = self.new_word(ctx, i, i, "word", cls)
        w.lemma = t.base
        w.surface_reading = reading
        w.content = True
        pick, potential = self.lookup_token(ctx, t, cls)
        if pick is None and not t.known and is_all_katakana(t.surface):
            e, _ = self.choose_name(t.surface, None, None)
            if e is not None:
                w.kind = w.cls = "name"
                apply_name(w, e, None)
                return w
        if pick is None and t.len >= 2 and t.surface[:1] in _POLITE_PREFIXES:
            # お待ち, ご案内: the word without its polite prefix
            rest = _cut_bytes(t.base, 3)
            rest_reading = self.base_reading(ctx, t)
            kana = is_all_kana(rest)
            noun = Want("noun", to_hiragana(rest), kana)
            if not kana and rest_reading is not None:
                noun.reading = _cut_bytes(rest_reading, 3)
            pick = self.choose_entry([rest], noun, lambda e, cand: kana or not cand.syn)
            if pick is not None:
                w.honorific = True
        if pick is None and not t.known and is_all_kana(t.surface):
            w.dict_form, w.reading = t.surface, to_hiragana(t.surface)
            w.key = t.surface + "/"
            if is_all_katakana(t.surface):
                w.gloss, w.short = "(a name or a foreign word)", "(name?)"
            else:
                w.gloss = "(not in the dictionary: often a sound or manner word)"
                w.short = "(sound?)"
            w.unknown = True
            return w
        if pick is not None:
            apply_entry(w, pick, cls)
            if pick.lemma:
                w.lemma = pick.lemma
            if potential:
                w.potential = True
            if pick.entry.functional and cls not in ("verb", "adj_i"):
                w.content = False
            if w.honorific:
                w.gloss = w.gloss + " (polite お / ご)"
            return w
        w.dict_form = t.base
        w.reading = self.base_reading(ctx, t)
        w.key = t.base + "/" + (w.reading or "")
        if (t.len == 1 and is_kanji(t.surface) and self.lexicon is not None
                and self.lexicon.has("kanji")):
            hits = self.lexicon.entries("kanji", t.surface)
            if hits:
                w.entry = hits[0].entry
                w.gloss = lexicon.gloss(hits[0].entry, GLOSS_CHARS, 2)
                w.short = lexicon.first_gloss(hits[0].entry)
                w.kanji_entry = True
        return w
