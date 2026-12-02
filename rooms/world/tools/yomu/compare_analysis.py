#!/usr/bin/env python3
# rooms/world/tools/yomu/compare_analysis.py — the proof against the
# original: runs the Yomu plugin (through original.py and dump_analysis.lua)
# and the World room's port (rooms/world/app/language) on the same sentences
# and compares their tokens and words field by field.
#
#   python3 rooms/world/tools/yomu/compare_analysis.py --ipadic <ipadic.dat> \
#       [--dicts <dictionaries folder>] [--show] [--list N] [<sentences file>]
#
# The sentences come from the file or from stdin, one per line: the
# sentence, then (separated by tabs) the book's furigana as
# "start,length,reading", `start` counted in characters from 0. --ipadic is
# the tokenizer dictionary (else the environment's YOMU_IPADIC).
# Without --dicts both sides analyse without a lexicon; with it both read
# the StarDict dictionaries below that folder, and the plugin's two tables
# (data/jmdict-pos.dat, data/word-levels.dat).
#
# Prints counts only and, for the first N sentences that differ (--list,
# default 20), the sentence's number and where it differs. Sentence text and
# the two values are printed only with --show: the sentences may be a book's.
# Exit status 1 when anything differs. Local machine only (it needs the plugin
# and KOReader's LuaJIT, named by YOMU_PLUGIN and YOMU_LUAJIT: original.py);
# standard library only; never mounted into the container.

import argparse
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# the port, and original.py beside this file (python3 -I leaves its folder out)
sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(HERE)), "app"), HERE]

import original
from language import analysis, tokenizer

TOKEN_FIELDS = ("surface", "start", "len", "known", "pos", "pos1", "pos2", "pos3", "ctype",
                "cform", "base", "reading", "kana_spelling", "kanji")
WORD_FIELDS = ("kind", "cls", "first", "last", "head_last", "start", "len", "surface", "lemma",
               "dict_form", "kanji_form", "reading", "surface_reading", "gloss", "short",
               "brief", "token_readings", "form", "content", "key", "rank", "jlpt", "index",
               "compound", "fixed", "value", "counter", "attributive", "explaining", "formal",
               "stutter", "unknown", "honorific", "potential", "kanji_entry", "suru",
               "noun_cls", "copula")


def present(pairs):
    """A dict of the pairs whose value is not None (the Lua side leaves nil out)."""
    return {key: value for key, value in pairs if value is not None}


def token_dict(t):
    out = present((name, getattr(t, name)) for name in TOKEN_FIELDS)
    if t.ruby is not None:
        out["ruby"] = [present((("text", p.text), ("rt", p.rt))) for p in t.ruby]
    return out


def entry_dict(e):
    """An entry by what identifies it: the dictionary's file name and the
    entry's number there, and its spellings and readings."""
    name = e.id.rsplit("/", 1)[-1].replace("\0", ":") if e.id else None
    return present((("id", name), ("word", e.word), ("heads", e.heads),
                    ("readings", e.readings)))


def word_dict(w, tokens):
    out = present((name, getattr(w, name)) for name in WORD_FIELDS)
    if w.entry is not None:
        out["entry"] = entry_dict(w.entry)
    if w.alternatives is not None:
        out["alternatives"] = [entry_dict(e) for e in w.alternatives]
    if w.steps is not None:
        out["steps"] = [step.id for step in w.steps]
    if w.step_tokens is not None:
        index_of = {id(t): k for k, t in enumerate(tokens)}
        out["step_tokens"] = [None if t is None else index_of[id(t)] for t in w.step_tokens]
    if w.particle is not None:
        p = w.particle
        out["particle"] = present((("gloss", p.gloss), ("role", p.role), ("link", p.link),
                                   ("ending", p.ending)))
    return out


def port_result(analyzer, text, ruby):
    """What the port makes of a sentence, in the shape of the plugin's dump."""
    try:
        a = analyzer.analyze(text, ruby)
    except Exception as error:      # the comparison reports it: one sentence must not end the run
        return {"error": type(error).__name__}
    out = {"tokens": [token_dict(t) for t in a.tokens],
           "words": [word_dict(w, a.tokens) for w in a.words]}
    if a.plain_tokens is not None:
        out["plain_tokens"] = [token_dict(t) for t in a.plain_tokens]
    return out


def parse_line(line):
    """(sentence, furigana or None) of an input line."""
    fields = line.split("\t")
    ruby = []
    for field in fields[1:]:
        parts = field.split(",", 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            ruby.append((int(parts[0]), int(parts[1]), parts[2]))
    return fields[0], ruby or None


def first_difference(a, b, path=""):
    """Where two results differ first: (path, value a, value b), or None."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            found = first_difference(a.get(key), b.get(key), path + "." + key if path else key)
            if found:
                return found
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return path + " (length)", len(a), len(b)
        for k, (x, y) in enumerate(zip(a, b)):
            found = first_difference(x, y, "%s[%d]" % (path, k))
            if found:
                return found
        return None
    # the plugin's numbers are floating point: 3 is 3.0 there
    same = a == b and (isinstance(a, bool) == isinstance(b, bool))
    return None if same else (path, a, b)


def main():
    parser = argparse.ArgumentParser(description="compare the Yomu plugin with its Python port")
    parser.add_argument("sentences", nargs="?", help="file of sentences (default: stdin)")
    parser.add_argument("--ipadic", default=os.environ.get("YOMU_IPADIC"),
                        help="the plugin's ipadic.dat (default: YOMU_IPADIC)")
    parser.add_argument("--dicts", help="folder of StarDict dictionaries: analyse with a lexicon")
    parser.add_argument("--show", action="store_true",
                        help="print the sentences that differ and the two values")
    parser.add_argument("--list", type=int, default=20, metavar="N",
                        help="how many differing sentences to name (default 20)")
    args = parser.parse_args()
    if not args.ipadic:
        parser.error("--ipadic (or YOMU_IPADIC) is needed")
    if args.sentences:
        with open(args.sentences, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
    else:
        lines = sys.stdin.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()     # the end of the last line; an empty line is an empty sentence

    script = os.path.join(HERE, "dump_analysis.lua")
    ipadic = os.path.abspath(args.ipadic)
    lex = None
    with tempfile.TemporaryDirectory(prefix="yomu-compare-") as cache:
        arguments = [ipadic]
        if args.dicts:
            arguments += [os.path.abspath(args.dicts), cache]
        dumped = original.run(script, "\n".join(lines) + "\n", arguments=arguments)
    theirs = [json.loads(line) for line in dumped.split("\n") if line]
    if len(theirs) != len(lines):
        sys.exit("the plugin answered %d of %d sentences" % (len(theirs), len(lines)))

    if args.dicts:
        from language import lexicon
        data = os.path.join(original.plugin_path(), "data")
        lex = lexicon.Lexicon.open_folder(args.dicts, os.path.join(data, "jmdict-pos.dat"),
                                          os.path.join(data, "word-levels.dat"))
    analyzer = analysis.Analyzer(tokenizer.Tokenizer.open(ipadic), lex)

    counts = {"tokens": 0, "words": 0, "plain_tokens": 0}
    errors = {"plugin": 0, "port": 0}
    differing = []
    for number, (line, their) in enumerate(zip(lines, theirs), 1):
        text, ruby = parse_line(line)
        ours = port_result(analyzer, text, ruby)
        errors["plugin"] += "error" in their
        errors["port"] += "error" in ours
        where = None
        for part in ("tokens", "words", "plain_tokens"):
            found = first_difference(ours.get(part), their.get(part), part)
            if found is None and "error" not in ours and "error" not in their:
                counts[part] += 1
            elif where is None:
                where = found or ("error", ours.get("error"), their.get("error"))
        if where is not None:
            differing.append((number, text, where))

    total = len(lines)
    print("sentences: %d (%s a lexicon)" % (total, "with" if lex else "without"))
    for part in ("tokens", "words", "plain_tokens"):
        print("identical %s: %d of %d" % (part.replace("_", " "), counts[part], total))
    print("errors: plugin %d, port %d" % (errors["plugin"], errors["port"]))
    print("sentences that differ: %d" % len(differing))
    for number, text, (path, ours, their) in differing[:args.list]:
        print("  sentence %d: %s" % (number, path))
        if args.show:
            print("    %s\n    port:   %r\n    plugin: %r" % (text, ours, their))
    sys.exit(1 if differing else 0)


if __name__ == "__main__":
    main()
