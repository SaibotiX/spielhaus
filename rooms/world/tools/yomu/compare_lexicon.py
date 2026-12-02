# rooms/world/tools/yomu/compare_lexicon.py — proves the World room's lexicon
# (rooms/world/app/language: stardict, dictzip, lexicon, entries, markup,
# levels) against the original it is carried over from: the same words are
# asked of the Yomu plugin's own Lua (dump_lexicon.lua, in KOReader's LuaJIT)
# and of the Python port, and every answer is compared field by field.
#
#   python3 -I rooms/world/tools/yomu/compare_lexicon.py [--show] [--mismatches N]
#                                                        [--every N] [--names N]
#
# Prints counts only and, for a word whose answers differ, the number of its
# line in the list of words and the fields that differ. The word itself and
# the two values are printed only with --show. Ends with status 1 when any
# answer differs.
#
# The words (about 60,000, built the same way on every run): every 10th
# headword of the word dictionary (--every), 2,000 headwords of each names
# dictionary (--names), kanji, every grammar and expression headword,
# readings in kana, conjugated forms, 500 strings that are in no dictionary,
# odd strings, and real entries damaged at random and markup put together
# at random (asked as if they were words, so that both parsers read the same
# broken HTML).
#
# Local machine only: the LuaJIT, the plugin and the dictionaries are named
# by YOMU_LUAJIT, YOMU_PLUGIN and YOMU_DICTS (original.py). The Lua side's
# index caches and the list of words go to a temporary folder (TMPDIR) that
# is removed at the end; nothing is written into the three places named.

import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
# the port, and original.py beside this file (python3 -I leaves its folder out)
sys.path[:0] = [os.path.join(ROOT, "rooms", "world", "app"), HERE]

import original
from language import lexicon, text

LUAJIT = original.luajit_path()
PLUGIN = original.plugin_path()
DICTS = original.dicts_path()

# The widths and counts yomu/analysis.lua asks meanings with (as in dump_lexicon.lua).
GLOSS_CHARS = 56
OTHER_CLASSES = ("counter", "particle", "aux", "noun", "verb")
POS_LINE = re.compile("<i>[^<]*</i><br>")

ODD = [
    "", " ", "a", "A", "ABC", "abc", "Abc", "aBC", "ＡＢＣ", "ｱｲｳ", "１２３", "123", "0", "&",
    "&amp;", "&lt;b&gt;", "&#x3042;", "&#12354;", "&#x26;amp;", "&nbsp;x&nbsp;", "&unknown;",
    "&#x41", "&#;", "&#x;", "&#0065;", "&#x00041;", "<b>bold</b> text", "a  b\tc", "食べる ",
    " 食べる", "食べる。", "𠮟る", chr(0x1F600), "<div>one</div><div>two</div>", "<div>x",
    "one<br>two<br/>three<br />four<br  /  >five<br", "<<a>>b<c", "a>b<c>d", "<i>Noun</i>",
    "to do (something), to make; (2) other", "(only) in brackets", "a (b (c) d) e, f",
    "a (b, c", "a) b, c (d", ", , first, second", "[x, y], z", "  spaced  out  ",
    '<div><big>猫</big><br><font color="green">ねこ</font><br>cat<br></div>',
    '<div><font color="green">りんご</font><br><ol><li>apple<br></li><li>apple tree</li></ol>',
    '<div><big>行く | 逝く|</big><font color="green">いく</font><i>Godan verb - Iku/Yuku '
    'special class; Intransitive verb</i><br>to go<br><small>x</small></div>',
    "JMdict (Japanese-English Vocabulary)", "JMnedict – Japanese People Names (ja-en)",
    "KANJIDIC2 (Kanji)", "Dictionary B (Kanji)", "Dictionary C (Grammar)", "日本語文法辞典",
    "Dictionary D (Keigo)", "敬語", "Dictionary E (idioms)", "Dictionary F (Expressions)", "EDICT",
    "ENAMDICT", "和英辞典", "Japanese English", "japanese-english", "Dictionary A",
    "DICTIONARY G (NAMES, KANJI)", "Ｊmdict",
]

# What markup at random is put together from: the tags, entities and words an
# entry is read by, whole and broken.
PIECES = [
    "<div>", "</div>", '<div class="x">', "<big>", "</big>", "<ol>", "</ol>", "<li>", "</li>",
    "<i>", "</i>", "<small>", "</small>", "<br>", "<br/>", "<br />", "<br", "<hr>", "<b>", "</b>",
    '<font color="green">', '<font color="red"> | </font>', "</font>", "<", ">", "&amp;", "&lt;",
    "&gt;", "&quot;", "&apos;", "&nbsp;", "&bogus;", "&#x3042;", "&#12354;", "&#65;", "&#x41;",
    "&#9;", "&", "#", ";", " ", "  ", "\t", "|", "(", ")", "[", "]", ",", "; ", "Noun",
    "Godan verb with 'ku' ending", "Ichidan verb", "Particle", "Family or surname", "Related: ",
    "Antonym: ", "See also ", "Kanji: ", "word usually written using kana alone", "archaic",
    "slang", "to go", "cat", "猫", "ねこ", "行く", "い", "x",
]

GODAN = {
    "u": "う った って わない います", "ku": "く いた いて かない きます",
    "gu": "ぐ いだ いで がない ぎます", "su": "す した して さない します",
    "tsu": "つ った って たない ちます", "nu": "ぬ んだ んで なない にます",
    "bu": "ぶ んだ んで ばない びます", "mu": "む んだ んで まない みます",
    "ru": "る った って らない ります",
}


# --------------------------------------------------------------------------
# The words
# --------------------------------------------------------------------------

def _headwords(sd, count=None, step=None):
    step = step or max(1, sd.idx_n // count)
    return [sd.entry_info(i)[0] for i in range(0, sd.idx_n, step)][:count]


def _first_entry(lex, role, word):
    found = lex.entries(role, word)
    return found[0].entry if found else None


def _conjugated(e, word):
    forms = []
    if e.conj and e.conj.get("v1") and word.endswith("る"):
        forms += [word[:-1] + tail for tail in ("た", "て", "ない", "ます", "られる")]
    for ending in e.godan or ():
        row = GODAN.get(ending, "").split()
        if row and word.endswith(row[0]):
            forms += [word[:-1] + tail for tail in row[1:]]
    if e.classes.get("adj_i") and word.endswith("い"):
        forms += [word[:-1] + tail for tail in ("く", "かった", "くない", "さ")]
    return forms


def _absent(lex, rng, count):
    """Strings that are in no dictionary."""
    alphabets = [[chr(c) for c in range(0x3041, 0x3094)], [chr(c) for c in range(0x30A1, 0x30F7)],
                 [chr(c) for c in range(0x4E00, 0x9FA0)], list("abcdefghijklmnopqrstuvwxyzQXZ")]
    words = []
    while len(words) < count:
        word = "".join(rng.choice(rng.choice(alphabets)) for _ in range(rng.randint(3, 9)))
        if not any(lex.lookup(role, word) for role in lexicon.ROLES):
            words.append(word)
    return words


def _damaged(lex, rng, count):
    """Real entries with pieces cut out, doubled or swapped for other markup."""
    inserts = ["&amp;", "&#x3042;", "&#12354;", "&nbsp;", "&nope;", "<br/>", "<br />", "(", ")",
               ", ", "; ", "</ol>", "<ol>", "<li>", "</li>", "<i>", "</i>", "<small>", "</small>",
               "</font>", '<font color="green">', "<hr>", "<big>", "</big>", " | ", "  ", "<div>"]
    sources = [sd for role in lexicon.ROLES for sd in lex.dicts[role]]
    words = []
    while len(words) < count:
        sd = rng.choice(sources)
        html = sd.definition(rng.randrange(sd.idx_n))[0]
        for _ in range(rng.randint(1, 4)):
            at, end = sorted((rng.randrange(len(html) + 1), rng.randrange(len(html) + 1)))
            end = min(end, at + 40)
            how = rng.randrange(4)
            if how == 0:
                html = html[:at] + html[end:]
            elif how == 1:
                html = html[:end] + html[at:end] + html[end:]
            elif how == 2:
                html = html[:at] + rng.choice(inserts) + html[at:]
            else:
                tags = [found.span() for found in re.finditer("<[^>]*>", html)]
                if tags:
                    at, end = rng.choice(tags)
                    html = html[:at] + html[end:]
        words.append(html)
    return words


def corpus(lex, every=10, names=2000):
    """The words to ask, as a list of (kind, words) without repetitions: every
    `every`th headword of the word dictionary and `names` headwords of each
    names dictionary, with what is derived from them."""
    rng = random.Random(20300520)
    vocab = lex.dicts["vocab"][0]
    tenth = _headwords(vocab, step=every)
    named = [word for sd in lex.dicts["names"] for word in _headwords(sd, count=names)]
    others = [word for sd in lex.dicts["kanji"] for word in _headwords(sd, step=10)]
    others += [word for role in ("grammar", "expr") for sd in lex.dicts[role]
               for word in _headwords(sd, step=1)]
    readings, forms = [], []
    for n, word in enumerate(tenth):
        e = _first_entry(lex, "vocab", word)
        if e and e.readings:
            readings.append(e.readings[0])
            if n % 50 == 0:
                readings.append(text.to_katakana(e.readings[0]))
            if n % 4 == 0:
                forms += _conjugated(e, word) + _conjugated(e, e.readings[0])
    for word in named:
        e = _first_entry(lex, "names", word)
        if e and e.readings:
            readings.append(e.readings[0])
    kinds = [
        ("headwords of the word dictionary (one in %d)" % every, tenth),
        ("headwords of the names dictionaries", named),
        ("kanji, grammar and expression headwords", others),
        ("readings in kana", readings),
        ("conjugated forms", forms),
        ("strings in no dictionary", _absent(lex, rng, 500)),
        ("odd strings and dictionary names", ODD),
        ("damaged entries", _damaged(lex, rng, 2000)),
        ("markup at random", ["".join(rng.choice(PIECES) for _ in range(rng.randint(3, 40)))
                              for _ in range(1500)]),
    ]
    seen, unique = set(), []
    for kind, words in kinds:
        kept = []
        for word in words:
            # one word per line, and LuaJIT's line reader stops at a NUL
            if word not in seen and not set(word) & set("\n\r\0"):
                seen.add(word)
                kept.append(word)
        unique.append((kind, kept))
    return unique


# --------------------------------------------------------------------------
# The port's answer for a word, shaped as dump_lexicon.lua prints the original's
# --------------------------------------------------------------------------

def _keys(mapping):
    return None if mapping is None else sorted(mapping)


def _entry(e, role):
    classes = sorted(e.classes) + [""]
    if role == "vocab":
        classes += [c for c in OTHER_CLASSES if c not in e.classes]
    glosses = {}
    for c in classes:
        cls = c or None
        glosses[c] = [lexicon.gloss(e, GLOSS_CHARS, 3, cls), lexicon.gloss(e, GLOSS_CHARS, 2, cls),
                      lexicon.first_gloss(e, cls), lexicon.brief_gloss(e, cls)]
    return {
        "word": e.word, "heads": list(e.heads), "readings": list(e.readings),
        "senses": [{"pos": list(s.pos), "gloss": s.gloss, "tags": list(s.tags),
                    "classes": _keys(s.classes)} for s in e.senses],
        "generic": e.generic, "kana_only": e.kana_only, "usually_kana": e.usually_kana,
        "conj": _keys(e.conj), "godan": _keys(e.godan), "irregular": e.irregular,
        "suru_noun": e.suru_noun, "temporal": e.temporal, "name_type": e.name_type,
        "classes": _keys(e.classes), "first_class": e.first_class, "functional": e.functional,
        "rare": e.rare, "marked": e.marked, "usually_kana_first": e.usually_kana_first,
        "dict_name": e.dict_name, "role": e.role,
        "pos_info": {pos: dict(lexicon.pos_info(pos)) for s in e.senses for pos in s.pos},
        "gloss": glosses, "keys": list(lexicon.PosTable.keys(e)),
        "long": [lexicon.gloss(e, 110, 4), lexicon.gloss(e, 48, 3), lexicon.gloss(e, 30, 2),
                 lexicon.gloss(e), lexicon.brief_gloss(e, None, 40), lexicon.gloss(e, 0, 1),
                 lexicon.gloss(e, 5, 9)],
    }


def _candidate(lex, hit, e, term):
    sd = hit.sd
    word, offset, size = sd.entry_info(hit.index)
    html, kind = sd.definition(hit.index)
    out = {
        "dict": sd.name, "index": hit.index, "syn": hit.syn, "order": hit.order, "term": hit.term,
        "info": [word, offset, size], "type": kind, "divs": lexicon.div_texts(html),
        "clean": lexicon.clean_text(html), "entry": _entry(e, sd.role),
        "id": e.id[len(DICTS) + 1:] if e.id.startswith(DICTS + "/") else e.id,
        "level": list(lex.word_level(e)),
        "levels": [[r, *lex.word_level(e, r)] for r in e.readings],
        "term_ranks": [lex.spelling_rank(term, r) for r in e.readings[:4]],
        "ranks": [lex.spelling_rank(h, r) for h in e.heads[:4] for r in e.readings[:4]],
    }
    if sd.role == "vocab":
        out["from_table"] = lex.pos_table.lookup(e) if lex.pos_table else None
        bare = lexicon.parse_entry(POS_LINE.sub("", html), word, lex.pos_table)
        out["bare"] = _entry(bare, "vocab")
    return out


def _level_of(lex, key):
    found = lex.levels.get(key) if lex.levels else None
    return list(found) if found else None


def answer(lex, term):
    roles, prefix = {}, {}
    for role in lexicon.ROLES:
        # entries() is lookup() with each hit's entry parsed
        entries = lex.entries(role, term) if lex.has(role) else []
        hits = lex.lookup(role, term) if lex.has(role) else []
        if len(entries) != len(hits) or any(c.syn != hit.syn or c.order != hit.order
                                            for c, hit in zip(entries, hits)):
            raise AssertionError("entries() and lookup() disagree")
        roles[role] = [_candidate(lex, hit, c.entry, term) for c, hit in zip(entries, hits)]
        prefix[role] = [any(sd.has_prefix(p) for sd in lex.dicts[role])
                        for p in (term, term[:1], term[:2])]
    return {
        "roles": roles, "prefix": prefix, "hash": list(lexicon.hash(term)),
        "guess": lexicon.guess_role(term), "clean": lexicon.clean_text(term),
        "divs": lexicon.div_texts(term), "parsed": _entry(lexicon.parse_entry(term, "x"), None),
        "parsed_with_table": _entry(lexicon.parse_entry(term, "x", lex.pos_table), None),
        "pair": _level_of(lex, term + "\t" + term), "whole": _level_of(lex, "=\t" + term),
    }


def differences(ours, theirs, path, show):
    """The fields at which two answers differ, as (path, ours, theirs). A value
    that is None on the port's side is a key the Lua leaves out."""
    if isinstance(ours, dict) and isinstance(theirs, dict):
        ours = {key: value for key, value in ours.items() if value is not None}
        for n, key in enumerate(sorted(set(ours) | set(theirs))):
            # the keys below pos_info are text of an entry: numbered unless shown
            name = key if show or not path.endswith("pos_info") else "#%d" % n
            if key in ours and key in theirs:
                yield from differences(ours[key], theirs[key], "%s.%s" % (path, name), show)
            else:
                yield "%s.%s" % (path, name), ours.get(key), theirs.get(key)
    elif isinstance(ours, list) and isinstance(theirs, list) and len(ours) == len(theirs):
        for n, (one, other) in enumerate(zip(ours, theirs)):
            yield from differences(one, other, "%s[%d]" % (path, n), show)
    elif type(ours) is not type(theirs) or ours != theirs:
        yield path, ours, theirs


# --------------------------------------------------------------------------

def compare(lex, words, show, limit):
    """Asks both sides for every word; returns (compared, identical)."""
    luajit_folder = os.path.dirname(LUAJIT)
    compared = identical = printed = 0
    with tempfile.TemporaryDirectory(prefix="yomu-compare-") as scratch:
        cache = os.path.join(scratch, "cache")
        os.mkdir(cache)
        listed = os.path.join(scratch, "words")
        with open(listed, "w", encoding="utf-8", newline="") as handle:
            handle.write("".join(word + "\n" for word in words))
        with open(listed, "rb") as stdin, open(os.path.join(scratch, "errors"), "w+b") as errors:
            asked = subprocess.Popen(
                [LUAJIT, os.path.join(HERE, "dump_lexicon.lua")], stdin=stdin, stderr=errors,
                stdout=subprocess.PIPE, cwd=luajit_folder,
                env=dict(os.environ, YOMU_PLUGIN=PLUGIN, YOMU_DICTS=DICTS, YOMU_CACHE=cache))
            try:
                for number, (word, line) in enumerate(zip(words, asked.stdout), 1):
                    theirs = json.loads(line.decode("utf-8", "replace"))
                    try:
                        ours = answer(lex, word)
                    except Exception as error:  # reported as a difference, never hidden
                        ours = {"error": type(error).__name__}
                    found = list(differences(ours, theirs, "", show))
                    compared += 1
                    identical += not found
                    if found and printed < limit:
                        printed += 1
                        print("line %d: %s" % (number, ", ".join(path for path, _, _ in found[:6])))
                        if show:
                            print("    word: %r" % word[:200])
                            for path, one, other in found[:6]:
                                print("    %s\n        port:     %.300r\n        original: %.300r"
                                      % (path, one, other))
            except BaseException:
                asked.kill()  # nobody reads what it prints any more
                raise
            finally:
                asked.stdout.close()
                status = asked.wait()
            errors.seek(0)
            complaint = errors.read().decode("utf-8", "replace")
    if status != 0 or compared != len(words):
        raise SystemExit("the original stopped after %d of %d words (status %d): %s"
                         % (compared, len(words), status, complaint.strip()[-400:]))
    return compared, identical


def main():
    parser = argparse.ArgumentParser(description="Compare the lexicon's port with the original.")
    parser.add_argument("--show", action="store_true",
                        help="print the words that differ and both values")
    parser.add_argument("--mismatches", type=int, default=40, metavar="N",
                        help="print at most N words that differ (default 40)")
    parser.add_argument("--every", type=int, default=10, metavar="N",
                        help="ask every Nth headword of the word dictionary (default 10)")
    parser.add_argument("--names", type=int, default=2000, metavar="N",
                        help="ask N headwords of each names dictionary (default 2000)")
    options = parser.parse_args()
    for path, what in ((LUAJIT, "KOReader's LuaJIT (YOMU_LUAJIT)"),
                       (PLUGIN and os.path.join(PLUGIN, "yomu"), "the Yomu plugin (YOMU_PLUGIN)"),
                       (DICTS, "the dictionaries (YOMU_DICTS)")):
        if not path or not os.path.exists(path):
            raise SystemExit("missing: " + what)
    started = time.monotonic()
    data = os.path.join(PLUGIN, "data")
    lex = lexicon.Lexicon.open_folder(DICTS, os.path.join(data, "jmdict-pos.dat"),
                                      os.path.join(data, "word-levels.dat"))
    try:
        kinds = corpus(lex, max(1, options.every), max(1, options.names))
        for kind, words in kinds:
            print("%7d  %s" % (len(words), kind))
        words = [word for _, listed in kinds for word in listed]
        compared, identical = compare(lex, words, options.show, options.mismatches)
    finally:
        lex.close()
    print("%7d  words compared, %d identical, %d different (%.0f s)"
          % (compared, identical, compared - identical, time.monotonic() - started))
    return 0 if compared == identical else 1


if __name__ == "__main__":
    sys.exit(main())
