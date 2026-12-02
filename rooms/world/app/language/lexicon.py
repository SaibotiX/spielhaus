# rooms/world/app/language/lexicon.py — the dictionaries the World room reads
# meanings from, and what it knows about a word. Carries over
# yomu/lexicon.lua of the Yomu plugin; its reading of HTML
# lives in markup.py, its entry parsing in entries.py and its two small
# tables in levels.py, and everything the Lua's Lexicon table offers is
# reachable from here under the snake_case of its Lua name.
#
# A Lexicon is a set of StarDict dictionaries, each with a role:
#   * vocab   – words (JMdict), required for meanings,
#   * names   – people, places, other names (JMnedict),
#   * kanji   – single kanji (KANJIDIC2),
#   * grammar – grammar points, looked up by the pattern as written,
#   * expr    – set expressions (keigo and the like), looked up the same way.
# What a dictionary is used for is guessed from its name (the bookname of its
# .ifo), see guess_role.
#
# For the room:
#     from language import lexicon
#     lex = lexicon.Lexicon.open_folder(dict_root, pos_path, levels_path)
#     ...
#     lex.close()
# dict_root is a folder with one sub-folder per StarDict dictionary;
# pos_path and levels_path name the two .dat tables (either may be None: then
# that knowledge is simply absent). NoVocabulary (a LexiconError) is raised
# when no dictionary with the role "vocab" could be loaded, TableError when a
# table that was named is missing or damaged; lex.failed lists the
# dictionaries that could not be loaded, each with its reason.
#
# Apart from the names the port differs from the Lua in this: no table is
# bundled with the code (a Lexicon gets its tables or has none); several
# results come back as a tuple (word_level); the list of dictionaries that
# failed is the attribute `failed`; and the two caches are also emptied when
# what they hold grows past a size (a count alone does not bound memory when
# a dictionary is hostile or its entries are long). A hit's `order` counts
# from 1 as in the Lua: it is a term of the analysis's score, not an index
# into anything.

from language import stardict
from language.entries import (Entry, Sense, brief_gloss, first_gloss, gloss,
                              parse_entry, pos_info)
from language.levels import Levels, PosTable, TableError, hash
from language.markup import ascii_lower, clean_text, div_texts

ROLES = ["vocab", "names", "kanji", "grammar", "expr"]

# The caches are emptied when they hold more than this many answers (as in
# the Lua), more than this much definition text, or more than this many hits.
CACHE_LIMIT = 20000
CACHE_TEXT_LIMIT = 16 * 1024 * 1024
CACHE_HITS_LIMIT = 400000


class LexiconError(Exception):
    """The lexicon cannot be built as asked."""


class NoVocabulary(LexiconError):
    """No dictionary with the role "vocab" could be loaded."""


class Failure:
    """A dictionary that could not be loaded: its name and why."""

    __slots__ = ("name", "error")

    def __init__(self, name, error):
        self.name = name
        self.error = error


class Hit:
    """One entry found for a term: its dictionary, its number there, whether a
    synonym (a reading or a further spelling) led to it, the term, and its
    place among the hits of the lookup (from 1)."""

    __slots__ = ("sd", "index", "syn", "term", "order")

    def __init__(self, sd, index, syn, term, order):
        self.sd = sd
        self.index = index
        self.syn = syn
        self.term = term
        self.order = order


class Candidate:
    """One answer of Lexicon.entries: the parsed entry, and the hit's syn and order."""

    __slots__ = ("entry", "syn", "order")

    def __init__(self, entry, syn, order):
        self.entry = entry
        self.syn = syn
        self.order = order


def guess_role(name):
    """The role a dictionary probably has, from its name ("off" for none)."""
    n = ascii_lower(name)
    if "jmnedict" in n or "enamdict" in n or "names" in n:
        return "names"
    if "kanjidic" in n or "kanji" in n:
        return "kanji"
    if "grammar" in n or "文法" in n:
        return "grammar"
    if "keigo" in n or "expression" in n or "敬語" in n or "idiom" in n:
        return "expr"
    if ("jmdict" in n or "edict" in n or "japanese-english" in n or "japanese english" in n
            or "和英" in n):
        return "vocab"
    return "off"


def discover(dirs, roles=None):
    """The dictionaries below the given folders, each with its role (from
    `roles[name]`, else guessed), sorted by name. Nothing but the .ifo files
    is read."""
    found, seen = [], set()
    for folder in dirs:
        for ifo in stardict.find_ifos(folder):
            sd = stardict.StarDict.open(ifo)
            if sd is not None and sd.name not in seen:
                seen.add(sd.name)
                sd.role = (roles.get(sd.name) if roles else None) or guess_role(sd.name)
                found.append(sd)
    # by code point, which is the order of the names' UTF-8 bytes
    found.sort(key=lambda sd: sd.name)
    return found


def signature(found):
    """A string that changes when the set of dictionaries or their roles change."""
    return "|".join(sd.name + "=" + sd.role for sd in found)


class Lexicon:
    """The dictionaries by role, with caches of what was looked up and parsed."""

    def __init__(self, found=None, pos_table=None, levels=None):
        """Build a lexicon from discovered dictionaries (see discover): loads
        those that have a role; `failed` lists those that could not be loaded.
        `pos_table` and `levels` are the two tables (None or False: none)."""
        self.dicts = {role: [] for role in ROLES}
        self.pos_table = pos_table or None
        self.levels = levels or None
        self.failed = []
        self._owned = []
        self.clear_caches()
        for sd in found or []:
            if sd.role in self.dicts:
                try:
                    sd.load()
                except stardict.DictionaryError as error:
                    self.failed.append(Failure(sd.name, str(error)))
                else:
                    self.dicts[sd.role].append(sd)

    @classmethod
    def open_folder(cls, dict_root, pos_path, levels_path):
        """The lexicon of a folder with one sub-folder per dictionary, with the
        two tables at the given paths (None: without that table)."""
        tables = []
        try:
            for opener, path in ((PosTable.open, pos_path), (Levels.open, levels_path)):
                tables.append(opener(path) if path is not None else None)
            self = cls(discover([dict_root]), pos_table=tables[0], levels=tables[1])
        except BaseException:
            for table in tables:
                if table is not None:
                    table.close()
            raise
        self._owned = [table for table in tables if table is not None]
        if not self.has("vocab"):
            why = "; ".join("%s: %s" % (f.name, f.error) for f in self.failed)
            self.close()
            raise NoVocabulary("no dictionary for words (JMdict) could be loaded"
                               + (" (" + why + ")" if why else ""))
        return self

    def has(self, role):
        return len(self.dicts[role]) > 0

    def close(self):
        for listed in self.dicts.values():
            for sd in listed:
                close = getattr(sd, "close", None)
                if close:
                    close()
        # the tables open_folder opened are this lexicon's own; tables handed
        # in belong to whoever made them
        for table in self._owned:
            table.close()
        self._owned = []

    def lookup(self, role, term):
        """All entries of a role for a term (a spelling or a reading): a list
        of Hit. The list is cached: copy it before changing it."""
        key = role + "\0" + term
        hits = self.lookup_cache.get(key)
        if hits is not None:
            return hits
        hits = []
        for sd in self.dicts[role]:
            for r in sd.lookup(term):
                hits.append(Hit(sd, r.index, r.syn, term, len(hits) + 1))
        if len(self.lookup_cache) > CACHE_LIMIT or self._cached_hits > CACHE_HITS_LIMIT:
            self.lookup_cache, self._cached_hits = {}, 0
        self.lookup_cache[key] = hits
        self._cached_hits += len(hits)
        return hits

    def entry(self, hit):
        """The parsed entry of a hit."""
        sd = hit.sd
        key = "%s\0%s" % (sd.id, hit.index)
        e = self.entry_cache.get(key)
        if e is not None:
            return e
        word = sd.entry_info(hit.index)[0]
        html = sd.definition(hit.index)[0]
        e = parse_entry(html, word, self.pos_table if sd.role == "vocab" else None)
        e.dict_name = sd.name
        e.role = sd.role
        e.id = key
        if len(self.entry_cache) > CACHE_LIMIT or self._cached_text > CACHE_TEXT_LIMIT:
            self.entry_cache, self._cached_text = {}, 0
        self.entry_cache[key] = e
        self._cached_text += len(html)
        return e

    def entries(self, role, term):
        """Entries of a role for a term: a list of Candidate (entry, syn,
        order), syn being true when a synonym of the dictionary (a reading or
        a further spelling) led to the entry."""
        return [Candidate(self.entry(hit), hit.syn, hit.order) for hit in self.lookup(role, term)]

    def word_level(self, e, reading=None):
        """How common a word is and its JLPT level: (rank, level).

        e: a vocab entry; reading: the reading in use (default: the first).
        rank is 1 (most common) … 60, or 99 when the word is not marked as
        common; level is 5 … 1, or 0 for none.
        """
        if not self.levels or e is None:
            return 99, 0
        if e.level_cache is None:
            e.level_cache = {}
        if reading is None:
            reading = e.readings[0] if e.readings else e.word
        cached = e.level_cache.get(reading)
        if cached:
            return cached
        head = e.heads[0] if e.heads else ""
        found = self.levels.get("=" + head + "\t" + reading)
        if found is None:
            # another reading of the same word
            for r in e.readings:
                found = self.levels.get("=" + head + "\t" + r)
                if found is not None:
                    break
        rank, jlpt = found or (0, 0)
        cached = (rank if rank > 0 else 99, jlpt)
        e.level_cache[reading] = cached
        return cached

    def spelling_rank(self, spelling, reading):
        """rank of one way of writing a word (spelling + reading); 99 when that
        pair is not marked as common."""
        found = self.levels.get(spelling + "\t" + reading) if self.levels else None
        return found[0] if found and found[0] > 0 else 99

    def clear_caches(self):
        self.entry_cache, self._cached_text = {}, 0
        self.lookup_cache, self._cached_hits = {}, 0
