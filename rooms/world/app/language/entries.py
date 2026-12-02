# rooms/world/app/language/entries.py — what a dictionary entry says: the
# entry's HTML parsed into word, heads (spellings), readings and senses (part
# of speech, meaning, tags), what kind of word that makes it, and its
# meanings as one line. Carries over the section "Entries" of
# yomu/lexicon.lua of the Yomu plugin; the HTML itself is
# read with markup.py.

import re

from language import text
from language.markup import (SPACE, ascii_lower, between, br_split, clean_text, div_texts,
                             skip_space, strip_tags, trim, unescape, without)

_GREEN = '<font color="green">'


# What a JMdict part-of-speech name means for the analysis: (how the name
# begins, class, further flags). The first match wins. The beginnings are the
# Lua's patterns written for re.match ("aux. verb" has the Lua's "any one
# byte" where the name has its full stop).
_POS_CLASSES = tuple((re.compile(begins), cls, flags) for begins, cls, flags in (
    ("Ichidan verb - zuru", "verb", {"conj": "vz"}),
    ("Ichidan verb - kureru", "verb", {"conj": "v1"}),
    ("Ichidan verb", "verb", {"conj": "v1"}),
    ("Godan verb", "verb", {"conj": "v5"}),
    ("Suru verb", "verb", {"conj": "vs"}),
    ("Su verb", "verb", {"conj": "vs"}),
    ("Kuru verb", "verb", {"conj": "vk"}),
    ("Nidan verb", "verb", {"conj": "old"}),
    ("Yodan verb", "verb", {"conj": "old"}),
    ("Irregular", "verb", {"conj": "old"}),
    ("Noun or participle which takes the aux[\\x00-\\x7f] verb suru", "noun", {"suru": True}),
    ("Noun or verb acting prenominally", "prenoun", {}),
    ("Nouns which may take the genitive", "noun", {"no_adj": True}),
    ("Noun, used as a suffix", "suffix", {}),
    ("Noun, used as a prefix", "prefix", {}),
    ("Noun \\(temporal\\)", "noun", {"temporal": True}),
    ("Adverbial noun", "noun", {"adverbial": True}),
    ("Noun", "noun", {}),
    ("Pronoun", "pronoun", {}),
    ("Adjective \\(keiyoushi\\)", "adj_i", {}),
    ("Auxiliary adjective", "aux", {"conj": "adj_i"}),
    ("Adjectival nouns", "adj_na", {}),
    ("'taru' adjective", "adj_na", {}),
    ("Archaic/formal form of na-adjective", "adj_na", {}),
    ("Pre-noun adjectival", "prenoun", {}),
    ("Adverb", "adverb", {}),
    ("Particle", "particle", {}),
    ("Copula", "copula", {}),
    ("Auxiliary verb", "aux", {"conj": "verb"}),
    ("Auxiliary", "aux", {}),
    ("Conjunction", "conjunction", {}),
    ("Interjection", "interjection", {}),
    ("Expressions", "expression", {}),
    ("Prefix", "prefix", {}),
    ("Suffix", "suffix", {}),
    ("Counter", "counter", {}),
    ("Numeric", "numeral", {}),
    ("Transitive verb", None, {"transitive": True}),
    ("Intransitive verb", None, {"intransitive": True}),
    ("Unclassified", None, {}),
))
_GODAN_ENDING = re.compile("with '([A-Za-z]+)' ending")
# How JMnedict names the kinds of names.
_NAME_WORDS = ("name", "surname", "station", "person")
_NAME_BEGINS = ("Company", "Organization", "Product", "Work of", "Place", "Character", "Deity",
                "Fiction", "Group", "Legend", "Mythology", "Religion", "Ship", "Event",
                "Creature", "Object", "Document", "Service", "Other")
# The names of the parts of speech are few; a dictionary that invents new
# ones without end does not fill memory with them.
_POS_INFO_LIMIT = 2000
_pos_info_cache = {}
_pos_names = {}


def pos_info(pos):
    """Class and flags of a part-of-speech name: {"class": "verb", "conj":
    "v5", …} (the class may be None). The dict is shared: read it only."""
    info = _pos_info_cache.get(pos)
    if info is not None:
        return info
    info = {"class": None}
    for begins, cls, flags in _POS_CLASSES:
        if begins.match(pos):
            info = {"class": cls}
            info.update(flags)
            if info.get("conj") == "v5":
                ending = _GODAN_ENDING.search(pos)
                info["ending"] = ending.group(1) if ending else None
                info["irregular"] = ("irregular" in pos or "special" in pos
                                     or "iku/yuku" in ascii_lower(pos))
            break
    if info["class"] is None and (any(word in pos for word in _NAME_WORDS)
                                  or pos.startswith(_NAME_BEGINS)):
        info = {"class": "name", "name_type": pos}
    if len(_pos_info_cache) >= _POS_INFO_LIMIT:
        _pos_info_cache.clear()
    _pos_info_cache[pos] = info
    return info


_NOT_A_MEANING = ("Related:", "Antonym:", "See also", "Kanji:")
_UNREAD = object()


def _sense_gloss(raw):
    s = without(without(raw, "<i>", "</i>"), "<small>", "</small>")
    for line in br_split(s):
        line = clean_text(line)
        if line != "" and not line.startswith(_NOT_A_MEANING):
            return line
    return None


class Sense:
    """One sense of an entry: pos (part-of-speech names), gloss (the meaning,
    None when the sense has none), tags, classes (set by parse_entry).

    A sense keeps its raw HTML: the meaning and the tags are only read out of
    it when they are asked for (most entries looked at while analysing are
    never shown).
    """

    __slots__ = ("pos", "raw", "classes", "_gloss", "_tags")

    def __init__(self, raw=None, gloss=_UNREAD, tags=None):
        self.pos = []
        self.raw = raw
        self.classes = None
        self._gloss = gloss
        self._tags = tags

    @property
    def gloss(self):
        if self._gloss is _UNREAD:
            self._gloss = _sense_gloss(self.raw or "")
        return self._gloss

    @property
    def tags(self):
        if self._tags is None:
            found = map(clean_text, between(self.raw or "", "<small>", "</small>"))
            self._tags = [tag for tag in found if tag != ""]
        return self._tags


def _parse_sense(s):
    sense = Sense(s)
    for names in between(s, "<i>", "</i>"):
        for one in clean_text(names).split(";"):
            if one != "":
                # every sense names its parts of speech anew: one string for each name
                one = trim(one)
                sense.pos.append(_pos_names.setdefault(one, one))
    if len(_pos_names) > _POS_INFO_LIMIT:
        _pos_names.clear()
    return sense


class Entry:
    """A parsed dictionary entry. Fields that the Lua leaves unset are None;
    conj, godan, classes and level_cache are dicts used as sets or maps."""

    __slots__ = ("word", "heads", "readings", "senses", "generic", "kana_only", "usually_kana",
                 "conj", "godan", "irregular", "suru_noun", "temporal", "name_type", "classes",
                 "first_class", "functional", "rare", "marked", "usually_kana_first",
                 "dict_name", "role", "id", "level_cache")

    def __init__(self, word):
        self.word = word
        self.heads = []
        self.readings = []
        self.senses = []
        self.generic = self.kana_only = self.usually_kana = None
        self.conj = self.godan = self.irregular = self.suru_noun = self.temporal = None
        self.name_type = self.classes = self.first_class = self.functional = None
        self.rare = self.marked = self.usually_kana_first = None
        self.dict_name = self.role = self.id = self.level_cache = None


_RARE_TAGS = frozenset(("archaic", "obsolete term", "obsolete", "rare term", "dated term",
                        "historical term", "obscure term"))
# "colloquial" is deliberately not one of them.
_MARKED_TAGS = frozenset(("slang", "internet slang", "manga slang", "vulgar expression or word",
                          "X-rated term", "derogatory", "sensitive", "vulgar"))
_UK_TAG = "word usually written using kana alone"


def _leading_big(body):
    """The spellings: Lua's match("^%s*<div>%s*<big>(.-)</big>")."""
    at = skip_space(body, 0)
    if not body.startswith("<div>", at):
        return None
    at = skip_space(body, at + 5)
    end = body.find("</big>", at + 5) if body.startswith("<big>", at) else -1
    return body[at + 5:end] if end >= 0 else None


def _head_part(body):
    """Where the spellings and readings end and the senses begin."""
    cut = body.find("<ol>")
    if cut < 0:
        cut = body.find("<i>")
    if cut >= 0:
        return body[:cut]
    # one sense and no POS line: spellings and readings end at the first
    # <br> after the green reading(s) (and their tags, like "no kanji")
    green = body.find(_GREEN)
    cut = body.find("<br>", green + len(_GREEN)) if green >= 0 else -1
    if cut >= 0 and "<li>" not in body[:cut]:
        return body[:cut]
    return ""


def _classify(e):
    classes, first_class = {}, None
    for sense in e.senses:
        sense.classes = {}
        for pos in sense.pos:
            info = pos_info(pos)
            cls, conj = info["class"], info.get("conj")
            if cls:
                sense.classes[cls] = True
                classes[cls] = True
                first_class = first_class or cls
            if conj and cls == "verb":
                e.conj = e.conj or {}
                e.conj[conj] = True
                if info.get("ending"):
                    e.godan = e.godan or {}
                    e.godan[info["ending"]] = True
                if info.get("irregular"):
                    e.irregular = True
            if conj == "adj_i":
                classes["adj_i_like"] = True
            if info.get("suru"):
                e.suru_noun = True
            if info.get("temporal"):
                e.temporal = True
            if info.get("name_type"):
                e.name_type = e.name_type or info["name_type"]
    e.classes, e.first_class = classes, first_class
    # every sense is a particle, auxiliary, copula or conjunction: a function word
    e.functional = bool(e.senses) and all(
        c.get("particle") or c.get("aux") or c.get("copula") or c.get("conjunction")
        for c in (sense.classes for sense in e.senses))


def parse_entry(html, word, pos_table=None):
    """Parse a dictionary entry. Made for the JMdict / JMnedict StarDict
    layout (<big>spellings</big>, readings in green, <ol><li><i>POS</i><br>
    meaning</li></ol>), with a plain-text fallback for any other dictionary.

    html: the definition; word: the index headword; pos_table: a PosTable for
    entries without POS lines (may be None).
    """
    e = Entry(word)
    cut = html.find("<hr>")
    body = html if cut < 0 else html[:cut]
    big = _leading_big(body)
    if big is not None:
        heads = (trim(unescape(h)) for h in strip_tags(big).split("|") if h != "")
        e.heads = [h for h in heads if h != ""]
    head_part = _head_part(body)
    readings = map(clean_text, between(head_part, _GREEN, "</font>"))
    e.readings = [r for r in readings if r != ""]
    opened = body.find("<ol>")
    closed = body.find("</ol>", opened + 4) if opened >= 0 else -1
    if closed >= 0:
        e.senses = [_parse_sense(li) for li in between(body[opened + 4:closed], "<li>", "</li>")]
    elif head_part != "":
        e.senses = [_parse_sense(body[len(head_part):])]
    if not e.senses or e.senses[0].gloss is None:
        # another kind of dictionary: keep the text blocks that aren't just the headword
        parts = [t for t in div_texts(body) if t != word]
        e.senses = [Sense(gloss="; ".join(parts), tags=[])]
        e.generic = True
    if pos_table and not e.generic and not any(sense.pos for sense in e.senses):
        found = pos_table.lookup(e)
        if found:
            for i, sense in enumerate(e.senses):
                sense.pos = found[i] if i < len(found) else found[-1]
    e.kana_only = not e.heads
    e.usually_kana = _UK_TAG in body  # in any sense
    _classify(e)
    for tag in e.senses[0].tags:
        if tag in _RARE_TAGS:
            e.rare = True
        if tag in _MARKED_TAGS:
            e.marked = True
        if tag == _UK_TAG:
            e.usually_kana_first = True
    return e


def _of_class(e, cls):
    """The senses of a word class, or all senses when the class has none."""
    chosen = []
    if cls:
        chosen = [sense for sense in e.senses if sense.classes and sense.classes.get(cls)]
    return chosen or e.senses


def gloss(e, max_chars=None, max_senses=None, cls=None):
    """Meanings of an entry as one line: the first senses, joined with "; ",
    up to `max_chars` (60) and `max_senses` (3). With `cls`, the senses of
    that word class come first."""
    max_chars = 60 if max_chars is None else max_chars
    max_senses = 3 if max_senses is None else max_senses
    out, total = [], 0
    for i, sense in enumerate(_of_class(e, cls)):
        if i >= max_senses:
            break
        g = sense.gloss
        if g:
            length = len(g)
            if out and total + length > max_chars:
                break
            out.append(g)
            total += length + 2
    return text.truncate("; ".join(out), max_chars)


def _first_item(g):
    """The first item of a meaning: up to the first comma or semicolon outside brackets."""
    depth = 0
    for i, c in enumerate(g):
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif c in ",;" and depth <= 0:
            first = trim(g[:i])
            if first != "":
                return first
    return trim(g)


def first_gloss(e, cls=None):
    """The first meaning of an entry ("to write, to compose; to draw" → "to
    write"). With `cls`, the first sense of that word class is used."""
    if e is None:
        return None
    if cls:
        for sense in e.senses:
            if sense.classes and sense.classes.get(cls) and sense.gloss:
                return _first_item(sense.gloss)
    for sense in e.senses:
        if sense.gloss:
            return _first_item(sense.gloss)
    return None


def _without_brackets(s):
    """s without what stands in round brackets, and the space before it:
    Lua's gsub("%s*%b()", "")."""
    # where the bracket opened at a position closes (what %b() matches from there)
    closes, pending = {}, []
    for i, c in enumerate(s):
        if c == "(":
            pending.append(i)
        elif c == ")" and pending:
            closes[pending.pop()] = i
    if not closes:
        return s
    out, at, opened = [], 0, 0
    while at < len(s):
        if opened <= at:
            opened = skip_space(s, at)  # the end of the white space from here
        if opened in closes:
            at = closes[opened] + 1
        else:
            out.append(s[at])
            at += 1
    return "".join(out)


def brief_gloss(e, cls=None, max_chars=None):
    """A meaning short enough to stand under a phrase: the first item of the
    first sense, and that of the second sense too when both fit in
    `max_chars` (22). The first sense alone is often not the one meant."""
    if e is None:
        return None
    max_chars = 22 if max_chars is None else max_chars
    first = second = None
    for sense in _of_class(e, cls):
        g = sense.gloss
        if g:
            item = _without_brackets(_first_item(g)).lstrip(SPACE)
            if item != "":
                if first is None:
                    first = item
                elif item != first:
                    second = item
                    break
    if first is None:
        return first_gloss(e, cls)
    # the Lua measures this fit in bytes, not characters: kept, so that both
    # give the same line for a meaning with letters outside ASCII
    if second is not None and len((first + second).encode("utf-8", "replace")) + 2 <= max_chars:
        return first + "; " + second
    return first
