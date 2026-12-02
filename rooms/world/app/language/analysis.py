# rooms/world/app/language/analysis.py — from a sentence to the words a
# reader would look up. Carried over from the Yomu plugin's
# yomu/analysis.lua.
#
# The tokenizer cuts a sentence into morphemes (答え / て / い / た). The
# analysis puts them back together the way a learner thinks of them:
#   * a conjugated word is one word with its dictionary form and the steps
#     that lead from it (答えていた ← 答える · ている · past),
#   * what the dictionary lists as one entry is one word (手に入れる, 十円玉,
#     あっという間に), wherever the tokenizer cut it,
#   * every word gets the dictionary entry that fits its part of speech, its
#     reading (the book's own furigana first) and how common the word is,
#   * names come from the name dictionaries, numbers are read as numbers.
#
#     from language import analysis, tokenizer
#     tk = tokenizer.Tokenizer.open("/path/to/ipadic.dat")   # tokenizer.IpadicError
#                                         # when it is not usable
#     an = analysis.Analyzer(tk, lexicon)                    # lexicon may be None: no meanings
#     result = an.analyze("花子は答えていた。", ruby=None)
#     for w in result.words:
#         w.kind, w.cls, w.surface, w.lemma, w.dict_form, w.reading, w.surface_reading,
#         w.gloss, w.short, w.steps, w.content, w.key, w.rank, w.jlpt, w.start, w.len
#
# `ruby` is the book's furigana for the sentence: [(start, length, rt), …],
# `start` and `length` in characters, counted from 0. Every position in the
# result counts from 0 as well: characters for `start`, tokens for a word's
# `first` and `last` (which is included). What a word is says words.Word; a
# field the plugin leaves unset is None here (a word without endings has
# steps None, without a dictionary gloss None).
#
# The analyzer's parts live beside this file: words.py (what a word is),
# readings.py, choice.py (the entry for a word), compounds.py, names.py,
# counting.py, singles.py and conjugation.py. An Analyzer keeps nothing of a
# sentence; one serves the whole program.

from language.choice import PREFERRED, Choice
from language.compounds import Compounds
from language.conjugation import Conjugation
from language.counting import Counting
from language.furigana import reading_groups
from language.names import Names
from language.readings import Readings, book_reading, span_reading
from language.singles import Singles
from language.words import NOUNISH, Word, is_punct, is_solid, token_class


class Sentence:
    """An analysed sentence: its `text`, its `tokens` (tokenizer.Token), its
    `words` (words.Word), the book's furigana as given (`ruby`) and per
    character (`group`: for each character the furigana.Group it belongs to
    or None; the whole is None without furigana). `plain_tokens` is the
    tokenization kuromoji gives, for furigana that follow kuromoji's cuts
    exactly; it is kept only when `tokens` may differ
    from it (a kana spelling was used, or the book prints furigana), else it
    is None."""

    __slots__ = ("text", "tokens", "plain_tokens", "words", "ruby", "group")

    def __init__(self, text, tokens, ruby):
        self.text = text
        self.tokens = tokens
        self.plain_tokens = None
        self.words = []
        self.ruby = ruby
        self.group = reading_groups(ruby, len(text))


class Analyzer(Conjugation, Singles, Counting, Names, Compounds, Choice, Readings):
    """An analyzer over a tokenizer and (optionally) the dictionaries."""

    def __init__(self, tokenizer, lexicon=None):
        self.tokenizer = tokenizer
        self.lexicon = lexicon

    def new_word(self, ctx, first, last, kind, cls):
        """A word over tokens first..last of the sentence."""
        return Word(ctx.tokens, first, last, kind, cls)

    def analyze(self, text, ruby=None):
        """Analyses a sentence; `ruby` is the book's furigana in it, or None.
        Returns a Sentence."""
        tokens, used_kana = self.tokenizer.tokenize(text, kana=True, ruby=ruby)
        ctx = Sentence(text, tokens, ruby)
        words = ctx.words
        i = 0
        while i < len(tokens):
            w = self._word_at(ctx, i)
            w.index = len(words)
            words.append(w)
            i = w.last + 1
        # readings of the words as written
        for w in words:
            if w.kind == "punct":
                continue
            if w.surface_reading is None:
                w.surface_reading = span_reading(ctx, w.first, w.last)
            elif w.last > w.head_last:
                # it is the reading of the head: the endings follow (笑っ + た)
                tail = span_reading(ctx, w.head_last + 1, w.last)
                w.surface_reading = None if tail is None else w.surface_reading + tail
        if used_kana or ctx.group is not None:
            # what kuromoji alone makes of it, for furigana that follow its cuts
            ctx.plain_tokens, _ = self.tokenizer.tokenize(text)
        return ctx

    def _word_at(self, ctx, i):
        """The word that starts at token i."""
        tokens = ctx.tokens
        t = tokens[i]
        if is_punct(t):
            j = i
            while j + 1 < len(tokens) and is_punct(tokens[j + 1]):
                j += 1
            return self.new_word(ctx, i, j, "punct", "symbol")
        prev = ctx.words[-1] if ctx.words else None
        w = self.copula_at(ctx, i, prev)
        if w is not None:
            return w
        w = self.compound_at(ctx, i)
        name = self.name_at(ctx, i)
        if name is not None and (w is None or name.last > w.last or (
                name.last == w.last and name.kind == "name" and token_class(t) == "name"
                and w.rank >= 99)):
            w = name
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if (w is None and token_class(t) == "prefix" and t.surface in ("お", "ご", "御")
                and nxt is not None and not is_punct(nxt)
                and token_class(nxt) not in ("particle", "aux")):
            # お + 持ち, ご + 案内: the word itself, said politely
            w = (self.compound_at(ctx, i + 1) or self.number_at(ctx, i + 1)
                 or self.single_at(ctx, i + 1, prev))
            w.first, w.start = i, t.start
            w.len = w.len + t.len
            w.surface = t.surface + w.surface
            w.surface_reading = None    # worked out by analyze, with the prefix
            w.honorific = True
            if w.gloss is not None:
                w.gloss = w.gloss + " (polite " + t.surface + ")"
        if w is None:
            w = self.number_at(ctx, i) or self.single_at(ctx, i, prev)
        if w.kind == "word":
            self.attach_chain(ctx, w)
        return w
