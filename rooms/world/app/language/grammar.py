# rooms/world/app/language/grammar.py — what the World room knows about
# Japanese grammar, as plain tables: what each conjugation ending adds, the
# little verbs that follow a て-form or a verb stem, what each particle does,
# and the nouns and verbs that work as grammar. Carried over from the Yomu
# plugin's yomu/grammar.lua; its number words (parse_number, number_readings)
# live in language/numerals.py and are reachable from here under the same
# names. Nothing here depends on a dictionary.

from language.numerals import Part, number_readings, parse_number


class Step:
    """One thing an ending adds to a verb or adjective. `label` is shown in
    lists (食べていた ← 食べる · ている · past), `gloss` is its short meaning
    (None for the plain ones), `note` is the explanation a reader asks for,
    `flags` (a dict of name: True) drive an English gloss."""

    __slots__ = ("id", "label", "gloss", "note", "flags")

    def __init__(self, id, label, gloss, flags, note):
        self.id = id
        self.label = label
        self.gloss = gloss
        self.note = note
        self.flags = {name: True for name in flags.split()}


# id, label, gloss, flags, note
_STEPS = (
    ("past", "past", None, "past", "た / だ: it happened, or it is done."),
    ("negative", "negative", None, "neg", "ない (written style: ぬ, ず; casual: ん): not."),
    ("polite", "polite", None, "polite",
     "ます / です: polite style. The meaning is the same as the plain form."),
    ("te", "て-form", None, "te",
     "Links to what follows: \"and\", \"and then\", \"because\"; on its own at the end, "
     "a request."),
    ("te_iru", "ている", "ongoing / state", "progressive",
     "ている: is …-ing right now, or is in the state that results (結婚している = is "
     "married). Often shortened to てる."),
    ("te_aru", "てある", "has been done", "state",
     "てある: someone did it on purpose and the result is still there (窓が開けてある = "
     "the window has been opened)."),
    ("te_shimau", "てしまう", "completely / regrettably", "completed",
     "てしまう: done completely, or it happened and that is a pity. Casual: ちゃう / じゃう."),
    ("te_oku", "ておく", "in advance", "in_advance",
     "ておく: do it now so that it is ready for later, or leave it as it is. Casual: とく."),
    ("te_miru", "てみる", "try and see", "try", "てみる: do it to see what happens."),
    ("te_kuru", "てくる", "toward now / here", "coming",
     "てくる: the action comes toward the speaker, or has been going on up to now "
     "(増えてきた = has been increasing)."),
    ("te_iku", "ていく", "onward / away", "going",
     "ていく: the action moves away, or goes on from now (増えていく = will keep "
     "increasing)."),
    ("te_kureru", "てくれる", "does it for me", "for_me",
     "てくれる: someone does it for the speaker (or their side). Honorific: てくださる."),
    ("te_morau", "てもらう", "have it done", "receive",
     "てもらう: get someone to do it for you. Humble: ていただく."),
    ("te_ageru", "てあげる", "do it for someone", "for_other",
     "てあげる: do it for someone else. Blunt: てやる."),
    ("te_hoshii", "てほしい", "want someone to", "want_other",
     "てほしい: the speaker wants someone else to do it."),
    ("te_kudasai", "てください", "please", "please", "てください: a polite request."),
    ("te_miseru", "てみせる", "show by doing", "",
     "てみせる: do it to show someone (or to prove one can)."),
    ("tai", "たい", "want to", "desire",
     "たい: the speaker wants to do it. It conjugates like an い-adjective (たくない, "
     "たかった)."),
    ("volitional", "volitional", "let's / I'll", "volitional",
     "(よ)う / ましょう: \"let's …\" or \"I will …\"; with と思う, an intention; with "
     "とする, an attempt."),
    ("imperative", "imperative", "do it!", "imperative", "A blunt command."),
    ("nasai", "なさい", "do it (firm)", "imperative",
     "なさい: a firm instruction, as from a parent or teacher."),
    ("conditional", "ば", "if", "conditional",
     "ば: if. What comes after is the result when the condition holds."),
    ("tara", "たら", "if / when", "conditional",
     "たら: if / when it has happened, then … Also for what one found on doing something."),
    ("tari", "たり", "things like", "such_as",
     "たり … たりする: doing things like … and …; or doing it on and off."),
    ("passive", "passive", "is done (by に)", "passive",
     "れる / られる: it is done to the subject; the doer takes に. Also used as a polite "
     "form, and for things one suffers from."),
    ("potential", "potential", "can", "potential",
     "The える form: can do it. What can be done usually takes が."),
    ("passive_potential", "られる", "can / is done", "passive_or_potential",
     "られる after a る-verb is either potential (can) or passive (is done); the sentence "
     "decides. A に-doer points to the passive."),
    ("causative", "causative", "make / let", "causative",
     "せる / させる: make or let someone do it; that person takes に or を."),
    ("sou", "そう", "looks like", "seems",
     "stem + そう: it looks as if it will … / looks … (after the plain form, そうだ means "
     "\"I hear that\")."),
    ("sugiru", "すぎる", "too much", "too_much", "stem + すぎる: too much, too …."),
    ("hajimeru", "始める", "begin to", "begin", "stem + 始める: begin to."),
    ("dasu", "出す", "start (suddenly)", "begin",
     "stem + 出す: start to, suddenly or without meaning to."),
    ("tsuzukeru", "続ける", "keep …-ing", "continue", "stem + 続ける: keep on doing."),
    ("owaru", "終わる", "finish", "finish", "stem + 終わる / 終える: finish doing."),
    ("au", "合う", "each other", "", "stem + 合う: do it to or with each other."),
    ("naosu", "直す", "again, properly", "", "stem + 直す: do it over again."),
    ("kiru", "きる", "completely", "",
     "stem + きる: do it to the end; きれない: cannot finish …-ing."),
    ("kakeru", "かける", "half-done / about to", "",
     "stem + かける: be about to, or have started and not finished."),
    ("komu", "込む", "into / deeply", "", "stem + 込む: into something, or thoroughly."),
    ("yasui", "やすい", "easy to", "easy", "stem + やすい: easy to do, apt to."),
    ("nikui", "にくい", "hard to", "hard", "stem + にくい / づらい / がたい: hard to do."),
    ("garu", "がる", "shows signs of", "",
     "がる: someone else shows that they feel it (ほしがる = seems to want)."),
    ("zu", "ず", "without / not", "without",
     "ず(に): without doing; in writing, simply \"not\"."),
    ("stem", "stem", "and …", "te",
     "The stem on its own links clauses in writing, like the て-form: \"…, and\"."),
    ("adverbial", "く-form", "adverb", "adverb",
     "い → く turns the adjective into an adverb (速く = quickly), also before なる "
     "(become) and ない."),
    ("sa", "さ", "-ness", "noun", "い → さ makes a noun of the quality (大きさ = size)."),
    ("nakya", "なきゃ", "must", "must",
     "なきゃ / なくちゃ: short for なければ (ならない) / なくては (いけない): must."),
    ("chau", "ちゃう", "= てしまう", "completed",
     "ちゃう / じゃう: casual てしまう: done completely, or regrettably."),
    ("teru", "てる", "= ている", "progressive",
     "てる / でる: casual ている: is …-ing, or is in that state."),
    ("toku", "とく", "= ておく", "in_advance",
     "とく / どく: casual ておく: do it in advance."),
    ("mai", "まい", "won't / probably not", "neg",
     "まい: a negative intention or guess (written style)."),
    ("beki", "べき", "should", "", "べき: should, ought to."),
    ("guess", "ろう", "probably", "guess",
     "(だ)ろう / たろう: the speaker's guess: probably, I suppose."),
)
STEPS = {row[0]: Step(*row) for row in _STEPS}


def _by_step(table):
    """Turns {step: "form form …"} into {form: step}."""
    return {form: step for step, forms in table.items() for form in forms.split()}


# Verbs after a て-form: dictionary form → step.
TE_AUX = _by_step({
    "te_iru": "いる 居る おる", "te_aru": "ある 有る", "te_shimau": "しまう 仕舞う",
    "te_oku": "おく 置く", "te_miru": "みる 見る", "te_kuru": "くる 来る",
    "te_iku": "いく ゆく 行く", "te_kureru": "くれる 呉れる くださる 下さる",
    "te_morau": "もらう 貰う いただく 頂く", "te_ageru": "あげる 上げる やる さしあげる",
    "te_hoshii": "ほしい 欲しい", "te_miseru": "みせる 見せる",
})

# Verbs and adjectives after a verb stem (連用形): dictionary form → step.
STEM_AUX = _by_step({
    "sugiru": "すぎる 過ぎる", "hajimeru": "始める はじめる", "dasu": "出す だす",
    "tsuzukeru": "続ける つづける", "owaru": "終わる おわる 終える おえる",
    "au": "合う あう", "naosu": "直す なおす", "kiru": "きる 切る きれる 切れる",
    "kakeru": "かける 掛ける", "komu": "込む こむ", "yasui": "やすい 易い",
    "nikui": "にくい 難い づらい 辛い がたい", "chau": "ちゃう じゃう ちまう じまう",
    "teru": "てる でる", "toku": "とく どく", "garu": "がる たがる",
})


class Particle:
    """What a particle does: `gloss` is a short meaning for word lists, `role`
    the tag of the phrase it closes, `link` is True when it ties a clause to
    the next one, `ending` is True for sentence-final particles (both None
    otherwise)."""

    __slots__ = ("gloss", "role", "link", "ending")

    def __init__(self, gloss, role, link=None, ending=None):
        self.gloss = gloss
        self.role = role
        self.link = link
        self.ending = ending


def _link(gloss, role):
    return Particle(gloss, role, link=True)


def _ending(gloss, role):
    return Particle(gloss, role, ending=True)


# By the particle's surface and the kind IPADIC gives it: the keys are
# "surface", "surface/kind" or "surface/kind/kind"; the most specific one wins.
PARTICLES = {
    "は": Particle("topic: \"as for …\"", "topic"),
    "が/格助詞": Particle("marks the subject", "subject"),
    "が/接続助詞": _link("but; and (softly linking)", "but"),
    "が": Particle("marks the subject", "subject"),
    "を": Particle("marks the object", "object"),
    "に/格助詞": Particle("to, at, in, on; by (passive)", "to / at"),
    "に/副詞化": Particle("makes an adverb (-ly): how something is done", "how"),
    "に": Particle("to, at, in, on", "to / at"),
    "へ": Particle("to, toward", "toward"),
    "で/格助詞": Particle("at, in (place of action); with, by (means)", "at / by"),
    "で": Particle("at, in; with, by", "at / by"),
    "と/格助詞": Particle("with; and; marks a quotation", "with"),
    "と/格助詞/引用": _link("marks what is said or thought", "quote"),
    "と/並立助詞": Particle("and", "and"),
    "と/接続助詞": _link("when, whenever, if", "when / if"),
    "と/副詞化": Particle("makes an adverb: how something is done", "how"),
    "と": Particle("with; and; quotation", "with"),
    "から/格助詞": Particle("from", "from"),
    "から/接続助詞": _link("because", "because"),
    "から": Particle("from; because", "from"),
    "まで": Particle("until, as far as; even", "until"),
    "までに": Particle("by (a deadline)", "by"),
    "より": Particle("than; from", "than"),
    "の/連体化": Particle("of, 's; links two nouns", "of"),
    "の/名詞": Particle("the one; turns a clause into a noun", "(noun)"),
    "の/終助詞": _ending("explains or asks (soft)", "(explaining)"),
    "の/格助詞": Particle("subject inside a describing clause (= が)", "subject"),
    "の": Particle("of, 's", "of"),
    "も": Particle("also, too; even", "also"),
    "や": Particle("and (among others)", "and"),
    "か/終助詞": _ending("question", "?"),
    "か": Particle("question; or", "?"),
    "とか": Particle("and, or (such as)", "such as"),
    "など": Particle("and so on; things like", "etc."),
    "なんか": Particle("things like (casual, belittling)", "etc."),
    "なんて": Particle("such a thing as (surprise, scorn)", "such as"),
    "だけ": Particle("only, just", "only"),
    "しか": Particle("nothing but (with a negative)", "only"),
    "ばかり": Particle("nothing but; just (did)", "just"),
    "ばっかり": Particle("nothing but; just (did)", "just"),
    "ほど": Particle("to the extent of; about", "extent"),
    "くらい": Particle("about; to the extent of", "about"),
    "ぐらい": Particle("about; to the extent of", "about"),
    "こそ": Particle("this very one (emphasis)", "(emphasis)"),
    "さえ": Particle("even", "even"),
    "すら": Particle("even", "even"),
    "でも/副助詞": Particle("even; or something", "even"),
    "でも": Particle("even; or something", "even"),
    "って": Particle("casual quotation or topic", "quote"),
    "って/格助詞": _link("casual quotation or topic", "quote"),
    "という": Particle("called; that says", "called"),
    "っていう": Particle("called; that says (casual)", "called"),
    "として": Particle("as (in the role of)", "as"),
    "について": Particle("about, concerning", "about"),
    "によって": Particle("by; depending on", "by"),
    "により": Particle("by; depending on", "by"),
    "にとって": Particle("for (from the viewpoint of)", "for"),
    "に対して": Particle("toward; in contrast to", "toward"),
    "にたいして": Particle("toward; in contrast to", "toward"),
    "において": Particle("in, at (formal)", "in"),
    "に関して": Particle("concerning", "about"),
    "とともに": Particle("together with", "with"),
    "をもって": Particle("by means of; as of", "by"),
    "ので": _link("because, so", "because"),
    "んで": _link("because, so (casual)", "because"),
    "のに": _link("although, even though", "although"),
    "けど": _link("but, though", "but"),
    "けれど": _link("but, though", "but"),
    "けれども": _link("but, though", "but"),
    "けども": _link("but, though", "but"),
    "ながら": _link("while (doing)", "while"),
    "つつ": _link("while (doing); even though", "while"),
    "し": _link("and what is more (giving reasons)", "and also"),
    "ば": _link("if", "if"),
    "たら": _link("if, when", "if"),
    "なら": _link("if (it is the case that)", "if"),
    "ても": _link("even if", "even if"),
    "て": _link("and (then)", "and"),
    "で/接続助詞": _link("and (then)", "and"),
    "ちゃ": _link("= ては: if (one does)", "if"),
    "じゃ": Particle("= では", ""),
    "たり": _link("things like …", "such as"),
    "だり": _link("things like …", "such as"),
    "ね": _ending("isn't it? (seeking agreement)", "right?"),
    "ねえ": _ending("isn't it? (seeking agreement)", "right?"),
    "よ": _ending("I tell you (new information)", "you know"),
    "よね": _ending("… right? (checking)", "right?"),
    "な/終助詞": _ending("reflecting; after a dictionary form: don't!", "(feeling)"),
    "な": _ending("reflecting; don't!", "(feeling)"),
    "なあ": _ending("reflecting, wishing", "(feeling)"),
    "わ": _ending("soft emphasis", "(soft)"),
    "ぞ": _ending("strong emphasis", "(strong)"),
    "ぜ": _ending("strong emphasis (rough)", "(strong)"),
    "さ": _ending("casual emphasis", "(casual)"),
    "かな": _ending("I wonder", "I wonder"),
    "かしら": _ending("I wonder", "I wonder"),
    "っけ": _ending("was it …? (trying to recall)", "was it?"),
    "もん": _ending("because (excuse)", "because"),
    "もの": _ending("because (excuse)", "because"),
    "じゃん": _ending("isn't it! (casual)", "right?"),
    "かも": _ending("maybe", "maybe"),
    "とも": Particle("of course; both; even if", "indeed"),
    "ずつ": Particle("each, at a time", "each"),
    "きり": Particle("only; since", "only"),
    "やら": Particle("and (what with); I wonder", "and"),
    "だの": Particle("and (and the like)", "and"),
    "へと": Particle("toward, into", "toward"),
    "には": Particle("to, at, in (as topic)", "to / at · topic"),
    "では": Particle("at, in, with (as topic)", "at · topic"),
    "にも": Particle("to, at, in … too", "to / at · also"),
    "でも/接続詞": Particle("but", "but"),
    "とは": Particle("as for (what is called)", "topic"),
    "からは": Particle("from (as topic)", "from · topic"),
}


def particle(surface, pos1, pos2):
    """The entry for a particle token (surface, IPADIC pos1 and pos2), or None."""
    found = None
    if pos1 and pos2:
        found = PARTICLES.get(surface + "/" + pos1 + "/" + pos2)
    if found is None and pos1:
        found = PARTICLES.get(surface + "/" + pos1)
    return found or PARTICLES.get(surface)


def _glossed(table):
    """Turns {gloss: "word word …"} into {word: gloss}."""
    return {word: gloss for gloss, words in table.items() for word in words.split()}


# Formal nouns (名詞-非自立): they need a clause or の before them.
FORMAL_NOUNS = _glossed({
    "thing, fact; turns a clause into a noun": "こと 事",
    "thing; (person)": "もの", "thing": "物", "person": "者",
    "the one; turns a clause into a noun": "の", "(explaining: のだ)": "ん",
    "way, manner; like; so that": "よう", "way, manner; like": "様",
    "for the sake of; because of": "ため 為", "should be, expected to": "はず 筈",
    "reason; that is why": "わけ 訳", "place; moment, point": "ところ 所",
    "place; moment": "とこ", "when, time": "とき 時", "while; among; inside": "うち 内",
    "as it is, unchanged": "まま 儘", "side, direction; the … one (comparing)": "ほう",
    "side, direction; way of doing": "方", "way of doing; person (polite)": "かた",
    "intention": "つもり 積もり", "as, just like": "とおり 通り",
    "other, besides": "ほか 他", "every time": "たび", "every time; degree": "度",
    "while, between": "あいだ 間", "after": "あと 後", "before; front": "まえ 前",
    "inside; among": "なか", "inside; among; in the middle of": "中",
    "on top; in addition": "うえ 上", "under": "した 下", "like, looks like": "みたい",
    "I hear that; looks like": "そう", "even though (blaming)": "くせ",
    "fault, because of": "せい", "thanks to": "おかげ",
    "as long as; limit": "かぎり 限り", "the moment that": "とたん 途端",
    "around the time": "ころ 頃", "tends to": "がち", "pretending": "ふり",
    "should": "べき", "feeling, mind": "気", "appearance, state": "さま",
    "instead": "かわり 代わり",
})

# The dictionary forms of the copula.
COPULA_BASES = frozenset(("だ", "です", "じゃ", "である", "や"))

# Verbs of saying and thinking (a clause + と before them is a quotation).
QUOTE_VERBS = frozenset((
    "言う いう 云う ゆう 思う おもう 考える かんがえる 聞く きく 訊く 書く 感じる 答える "
    "こたえる 叫ぶ さけぶ 呼ぶ 話す 信じる 伝える 申す おっしゃる 思える 願う 祈る 決める "
    "囁く ささやく 怒鳴る どなる 尋ねる たずねる 笑う わらう 呟く つぶやく 読む 聞こえる "
    "見える 知る 分かる わかる 気づく 気付く 思い出す 告げる 述べる 頼む たのむ 約束 説明 "
    "返事 報告 質問 想像 心配 決心 いえる 言える").split())


class Prohibition:
    """Sentence-final な after a dictionary form forbids; elsewhere it reflects."""

    __slots__ = ("surface", "role", "gloss")

    def __init__(self, surface, role, gloss):
        self.surface = surface
        self.role = role
        self.gloss = gloss


PROHIBITION = Prohibition("な", "don't!", "don't! (after the dictionary form of a verb)")
