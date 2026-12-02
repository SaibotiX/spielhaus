#!/usr/bin/env bash
# rooms/world/tools/lint.sh — the World room's lint: what must hold of every
# file of the room's own code, checked without running any of it.
#
#   bash rooms/world/tools/lint.sh
#
# It reads rooms/world/app and rooms/world/www (skipping __pycache__) and
# refuses:
#   - markup made from strings in the page (innerHTML and its kin, eval, new
#     Function): the page shows words from books and from the AI, as text
#   - SQL built from strings, a shell, a started process, serialising
#     modules, a dynamic Python import: the server needs none of them
#   - a Python import that is neither standard library nor the room's own,
#     and a Python file that does not parse
#   - a page file that is not a lower-case .js, .css or .json (the server
#     refuses to start on one), and a module that does not parse (when node
#     is on this machine)
#   - a file that does not begin by saying what it is for
#     (`rooms/world/<path> — ...`), a Markdown file of the room over its
#     budget of 200 lines
#   - an invisible or direction-changing character written raw (it hides or
#     reorders what a reader sees; a string that needs one names it by its
#     escape)
# It prints `file:line: <what>` for every hit and exits 1, else one line
# `lint: ok (<n> files)`. Run on a local machine or the host checkout;
# tools/ is never mounted into the container.
#
# No file is refused for its length: a file is for one thing, however long
# that thing is. Files over 700 lines are named in a
# line before the last one, as a question and never as a hit: is each still
# one thing? "Yes" is a full answer; three things in it are three files.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
command -v python3 >/dev/null 2>&1 || { echo "lint: python3 is missing" >&2; exit 2; }
exec python3 -I -S - <<'PY'
import ast
import os
import re
import shutil
import subprocess
import sys

LONG, MAX_MARKDOWN = 700, 200       # LONG: from here on the lint asks, and refuses nothing
INVISIBLE = ((0x80, 0x9f), (0x200b, 0x200f), (0x2028, 0x202e), (0x2060, 0x2069), (0xfeff, 0xfeff))
RULES = [
    (r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", "markup made from a string"),
    (r"(^|[^A-Za-z0-9_.])eval\s*\(|new\s+Function", "code made from a string"),
    (r"execute[a-z]*\s*\(\s*[rRbB]?[fF][rRbB]?[\"']", "SQL built with an f-string"),
    (r"execute[a-z]*\s*\(\s*(\"[^\"]*\"|'[^']*')\s*%", "SQL built with % formatting"),
    (r"execute[a-z]*\s*\([^)]*\.format\s*\(", "SQL built with .format"),
    (r"shell\s*=\s*True|subprocess|os\.(system|popen|spawn|fork|exec[lv])|\bpty\.", "a started process"),
    (r"\b(pickle|marshal|shelve|ctypes)\b", "a module the room must not use"),
    (r"__import__|import_module", "a dynamic import"),
]
HEAD = {".py": "# ", ".js": "// ", ".css": "/* "}
hits = []
long_files = []


def hit(path, line, what):
    hits.append("%s:%d: %s" % (path, line, what))


files = []
for root in ("app", "www"):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        files += [os.path.join(current, n) for n in sorted(names) if not n.endswith(".pyc")]
own = {name for name in os.listdir("app") if os.path.isdir(os.path.join("app", name))}
own |= {os.path.splitext(os.path.basename(p))[0] for p in files if p.endswith(".py")}
node = shutil.which("node")

for path in files:
    extension = os.path.splitext(path)[1]
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
    except UnicodeDecodeError:
        hit(path, 1, "not UTF-8 text")
        continue
    if len(lines) - 1 > LONG:
        long_files.append("%s (%d)" % (path, len(lines) - 1))
    for number, line in enumerate(lines, 1):
        for pattern, what in RULES:
            if re.search(pattern, line):
                hit(path, number, what)
        if any(low <= ord(char) <= high for char in line for low, high in INVISIBLE):
            hit(path, number, "an invisible or direction character written raw (write its escape)")
    if path.startswith("www/"):
        if not re.fullmatch(r"www/(?:[a-z0-9][a-z0-9_-]*/)*[a-z0-9][a-z0-9_-]*\.(?:js|css|json)", path):
            hit(path, 1, "a page file must be a lower-case .js, .css or .json")
    if extension in HEAD:
        folder = os.path.dirname(path) if os.path.basename(path) == "__init__.py" else path
        if not lines[0].startswith("%srooms/world/%s — " % (HEAD[extension], folder)):
            hit(path, 1, "the first line must say what the file is for: %srooms/world/%s — ..."
                % (HEAD[extension], folder))
    if extension == ".py":
        try:
            tree = ast.parse("\n".join(lines), filename=path)
        except SyntaxError as error:
            hit(path, error.lineno or 1, "does not parse with python3 %d.%d" % sys.version_info[:2])
            continue
        for found in ast.walk(tree):
            if isinstance(found, ast.Import):
                names = [alias.name for alias in found.names]
            elif isinstance(found, ast.ImportFrom) and not found.level:
                names = [found.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top not in sys.stdlib_module_names and top not in own:
                    hit(path, found.lineno, "an import that is not standard library (%s)" % top)
    elif extension == ".js" and node:
        with open(path, "rb") as handle:
            checked = subprocess.run([node, "--input-type=module", "--check"], stdin=handle,
                                     capture_output=True)
        if checked.returncode != 0:
            hit(path, 1, "does not parse as a module")

for name in sorted(os.listdir(".")):
    if name.endswith(".md"):
        with open(name, encoding="utf-8") as handle:
            count = len(handle.read().split("\n")) - 1
        if count > MAX_MARKDOWN:
            hit(name, 1, "over the budget of %d lines (%d): compress it or split it by topic"
                % (MAX_MARKDOWN, count))

if hits:
    print("\n".join(hits))
    print("lint: %d problem(s)" % len(hits), file=sys.stderr)
    sys.exit(1)
if long_files:
    print("lint: over %d lines, no fault; is each still one thing? %s" % (LONG, ", ".join(long_files)))
print("lint: ok (%d files%s)" % (len(files), "" if node else "; node is missing, modules not parsed"))
PY
