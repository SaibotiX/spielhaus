# rooms/world/app/language/conjugation.py — conjugation undone: the endings
# after a verb or adjective are attached to it and named step by step (食べ +
# させ + られ + なかっ + た: causative, passive, negative, past), and the
# copula in its forms is one word. Carried over from the section
# "Conjugation" of the Yomu plugin's yomu/analysis.lua.

from language import grammar
from language.words import NOUNISH, is_punct, token_class

# After these the word is closed: its last form says nothing more by itself.
_CLOSING = frozenset(("te", "conditional", "tara", "tari", "sou", "sa", "nakya", "zu"))
_TE_FORMS = frozenset(("連用タ接続", "連用形", "連用テ接続"))
_STEM_FORMS = frozenset(("連用形", "連用タ接続", "ガル接続"))


def add_step(w, step_id, tok=None):
    """Adds a conjugation step to a word; `tok` is the token that brought it."""
    step = grammar.STEPS.get(step_id)
    if step is None:
        return
    if w.steps is None:
        w.steps = []
    if w.form is None:
        w.form = {}
    w.steps.append(step)
    w.form.update(step.flags)
    # step_tokens runs beside steps from the first step that has a token
    if tok is not None and w.step_tokens is None:
        w.step_tokens = [None] * (len(w.steps) - 1)
    if w.step_tokens is not None:
        w.step_tokens.append(tok)


def _begins(value, prefix):
    return value is not None and value.startswith(prefix)


class Conjugation:
    """The part of the analyzer that attaches endings."""

    def attach_chain(self, ctx, w):
        """Attaches the endings after the head of a word (the tokens after
        w.head_last) and describes them. Extends w.last, w.len and w.surface."""
        toks = ctx.tokens
        count = len(toks)
        k = w.head_last
        cur = toks[k]
        cc = token_class(cur)
        if w.fixed:
            return
        inflecting = cc in ("verb", "adj_i") or (cc == "aux" and cur.ctype == "特殊・ナイ")
        nxt = toks[k + 1] if k + 1 < count else None
        # 満足 + そう: looks satisfied
        if (not inflecting and cc in ("adj_na", "noun") and nxt is not None
                and nxt.surface == "そう" and nxt.pos1 == "接尾" and nxt.pos2 == "助動詞語幹"):
            add_step(w, "sou", nxt)
            w.last, w.len = k + 1, nxt.start + nxt.len - w.start
            w.surface = w.surface + nxt.surface
            return
        # 勉強 + する: one verb
        if (not inflecting and cc in ("noun", "adj_na") and nxt is not None
                and nxt.pos == "動詞" and nxt.pos1 == "自立" and _begins(nxt.ctype, "サ変")
                and nxt.base == "する" and w.kind == "word"
                and (cur.pos1 == "サ変接続" or (w.entry is not None and w.entry.suru_noun))):
            k, cur = k + 1, nxt
            w.suru = True
            w.noun_cls, w.cls = w.cls, "verb"
            w.lemma = w.lemma + "する"
            if w.dict_form is not None:
                w.dict_form = w.dict_form + "する"
            if w.reading is not None:
                w.reading = w.reading + "する"
            inflecting = True
        if not inflecting:
            return
        if w.potential:
            add_step(w, "potential")
        while k + 1 < count and not is_punct(toks[k + 1]):
            nxt = toks[k + 1]
            step, taken, goes_on = self._ending(w, cur, nxt, toks[k + 2] if k + 2 < count else None)
            if step is None:
                break
            add_step(w, step, toks[k + taken])
            k += taken
            if not goes_on:
                break
            cur = toks[k]
        # what the last form says by itself
        cf = cur.cform or ""
        last_step = w.steps[-1].id if w.steps else None
        if last_step not in _CLOSING:
            if cf.startswith("命令"):
                if last_step not in ("te_kudasai", "nasai"):
                    add_step(w, "imperative")
            elif cf.startswith("仮定縮約"):
                add_step(w, "conditional")
            elif (token_class(cur) == "adj_i" and cf == "連用テ接続" and cur.pos1 == "自立"
                    and cur.ctype != "特殊・ナイ"):
                add_step(w, "adverbial")
            elif token_class(cur) == "verb" and cf == "連用形":
                add_step(w, "stem")
        if k > w.last:
            w.last = k
            w.len = toks[k].start + toks[k].len - w.start
            w.surface = "".join([t.surface for t in toks[w.first:k + 1]])

    def _ending(self, w, cur, nxt, after):
        """What the token `nxt` adds to a word whose last token is `cur`
        (`after` is the token after `nxt`): (step, tokens taken, whether more
        endings may follow), or (None, 0, False) when it is no ending."""
        pos, pos1, base = nxt.pos, nxt.pos1, nxt.base
        if pos == "動詞" and pos1 == "接尾":
            if base == "れる":
                return "passive", 1, True
            if base == "られる":
                # after a る-verb it is passive or potential; after a causative, passive
                if _begins(cur.ctype, "一段") or _begins(cur.ctype, "カ変"):
                    causative = w.form is not None and w.form.get("causative")
                    return "passive" if causative else "passive_potential", 1, True
                return "passive", 1, True
            if base in ("せる", "させる"):
                return "causative", 1, True
            if base == "がる":
                return "garu", 1, True
        elif pos == "助動詞":
            ctype = nxt.ctype
            if ctype == "特殊・タ":
                return ("tara", 1, False) if nxt.cform == "仮定形" else ("past", 1, True)
            if ctype == "特殊・ナイ":
                if _begins(nxt.cform, "仮定縮約"):
                    return "nakya", 1, False
                return "negative", 1, True
            if ctype == "特殊・ヌ" or base in ("ん", "ぬ"):
                return "zu" if nxt.surface == "ず" else "negative", 1, True
            if ctype == "特殊・マス":
                return "polite", 1, True
            if ctype == "特殊・タイ":
                return "tai", 1, True
            if base in ("う", "よう") and (cur.cform == "未然ウ接続" or cur.ctype == "特殊・マス"):
                return "volitional", 1, True
            if base == "う" and cur.ctype == "特殊・タ":
                return "guess", 1, True     # 着いたろう
            if base == "まい":
                return "mai", 1, True
            if ctype == "特殊・デス" and (token_class(cur) == "adj_i" or cur.ctype in (
                    "特殊・ナイ", "特殊・タイ", "特殊・タ")):
                return "polite", 1, True
        elif (pos == "助詞" and pos1 == "接続助詞" and nxt.surface in ("て", "で")
                and cur.cform in _TE_FORMS):
            # a little verb after the て-form: its step takes both tokens
            if (after is not None and after.pos in ("動詞", "形容詞") and after.pos1 == "非自立"
                    and after.base in grammar.TE_AUX):
                if after.base == "くださる" and _begins(after.cform, "命令"):
                    return "te_kudasai", 2, True
                return grammar.TE_AUX[after.base], 2, True
            return "te", 1, False
        elif pos == "助詞" and pos1 == "接続助詞" and nxt.surface == "ば" and cur.cform == "仮定形":
            return "conditional", 1, False
        elif pos == "助詞" and pos1 == "並立助詞" and nxt.surface in ("たり", "だり"):
            return "tari", 1, False
        elif (pos in ("動詞", "形容詞") and pos1 == "非自立" and base in grammar.STEM_AUX
                and cur.cform in _STEM_FORMS):
            return grammar.STEM_AUX[base], 1, True
        elif pos == "動詞" and pos1 == "非自立" and base == "なさる" and _begins(nxt.cform, "命令"):
            return "nasai", 1, True
        elif pos == "名詞" and pos1 == "接尾" and nxt.pos2 == "助動詞語幹" and nxt.surface == "そう":
            return "sou", 1, False
        elif pos == "名詞" and pos1 == "接尾" and nxt.surface == "さ" and token_class(cur) == "adj_i":
            return "sa", 1, False
        return None, 0, False

    def copula_at(self, ctx, i, prev):
        """The copula in its forms (だった, でした, だろう, じゃない, ではありません,
        である) starting at token i, as one word; None when token i is not a
        copula. `prev` is the word before it (or None)."""
        toks = ctx.tokens
        t = toks[i]
        form = {}

        def tok(at):
            return toks[at] if at < len(toks) else None

        def negation(at):
            # ない / ありません after で(は) / じゃ: its last token, or None
            a, b, c = tok(at), tok(at + 1), tok(at + 2)
            if a is None:
                return None
            if a.base == "ない" and a.pos in ("形容詞", "助動詞"):
                form["neg"] = True
                return at
            if (a.base == "ある" and b is not None and b.ctype == "特殊・マス"
                    and c is not None and c.base in ("ん", "ぬ")):
                form["neg"] = form["polite"] = True
                return at + 2
            return None

        nxt = tok(i + 1)
        topic = 1 if nxt is not None and nxt.pos == "助詞" and nxt.surface in ("は", "も") else 0
        if t.pos == "助動詞" and t.ctype in ("特殊・ダ", "特殊・デス"):
            if t.cform == "体言接続":
                return None     # な before a noun
            k = i
            if t.ctype == "特殊・デス":
                form["polite"] = True
            if t.surface == "で":
                # で + ある / は + ない / ござる
                if (topic == 0 and nxt is not None and nxt.base in ("ある", "ござる")
                        and nxt.pos != "名詞"):
                    k = i + 1
                    if nxt.base == "ござる":
                        form["polite"] = True
                        # ござん + す: ございます in an old-fashioned way of speaking
                        after = tok(k + 1)
                        if nxt.surface == "ござん" and after is not None and after.surface == "す":
                            k += 1
                else:
                    k = negation(i + 1 + topic)
                    if k is None:
                        return None
            elif t.cform == "仮定形":
                form["conditional"] = True
        elif (t.surface in ("じゃ", "で") and t.pos == "助詞" and prev is not None
                and prev.cls in NOUNISH):
            if t.surface == "で" and topic == 0:
                return None
            k = negation(i + 1 + (topic if t.surface == "で" else 0))
            if k is None:
                return None
        else:
            return None
        # endings: た, う, ます, です
        while True:
            nxt = tok(k + 1)
            if nxt is None or nxt.pos != "助動詞":
                break
            if nxt.ctype == "特殊・タ":
                form["conditional" if nxt.cform == "仮定形" else "past"] = True
            elif nxt.base == "う":
                form["guess"] = True
            elif nxt.ctype == "特殊・マス":
                form["polite"] = True
            elif nxt.ctype == "特殊・デス" and (form.get("neg") or form.get("past")):
                form["polite"] = True
            elif nxt.ctype == "特殊・ナイ" and toks[k].base == "ある":
                form["neg"] = True
            elif nxt.base in ("ん", "ぬ") and toks[k].ctype == "特殊・マス":
                form["neg"] = True
            else:
                break
            k += 1
        w = self.new_word(ctx, i, k, "aux", "copula")
        w.lemma = w.dict_form = "だ"
        w.form = form
        w.copula = True
        short = "is not" if form.get("neg") else "is"
        if form.get("past"):
            short = "was not" if form.get("neg") else "was"
        if form.get("guess"):
            short = "probably " + short
        if form.get("conditional"):
            short = "if it " + short
        w.short = short
        w.gloss = "to be: " + short + (" (polite)" if form.get("polite") else "")
        w.key = "A/だ"
        return w
