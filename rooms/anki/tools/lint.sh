#!/usr/bin/env bash
# rooms/anki/tools/lint.sh — the Anki room's lint: what must hold of every
# file of the room's own code, checked without running any of it.
#
#   bash rooms/anki/tools/lint.sh
#
# It reads rooms/anki/app and rooms/anki/www (skipping __pycache__) and
# refuses:
#   - markup made from strings in a page (innerHTML and its kin), and code
#     made from a string (eval, new Function): the pages show deck names,
#     cards' fields and Anki's sentences, always as text. The one file that
#     may build markup is the card frame's own script (www/frame/boot.js):
#     showing a card's HTML is its job, and it runs shut off from the room
#   - SQL built from strings in an execute call, a shell, serialising
#     modules, a dynamic Python import
#   - a started process anywhere but in the one file that starts Anki's
#     engine (app/engine/process.py), and ctypes anywhere but in main.py
#     (which closes the room's own process with it)
#   - a Python import that is neither standard library nor the room's own;
#     only the files that run inside Anki's own Python (app/bridge) may
#     import Anki's library, and the room's program imports nothing from
#     there but the message format (bridge.frames)
#   - a Python file that does not parse, a page file that is not a
#     lower-case .js or .css (the server refuses to start on one), and a
#     module that does not parse (when node is on this machine)
#   - a file that does not begin by saying what it is for
#     (`rooms/anki/<path> — ...`)
#   - an invisible or direction-changing character written raw (it hides or
#     reorders what a reader sees; a string that needs one names it by its
#     escape)
# It prints `file:line: <what>` for every hit and exits 1, else one line
# `lint: ok (<n> files)`. Run on a local machine or the host checkout;
# tools/ is never mounted into the container.
#
# No file is refused for its length: a file is for one thing, however long
# that thing is. Files over 700 lines are named in a line before the last
# one, as a question and never as a hit: is each still one thing? "Yes" is
# a full answer; three things in one file are three files.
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

LONG = 700                                   # from here on the lint asks, and refuses nothing
INVISIBLE = ((0x80, 0x9f), (0x200b, 0x200f), (0x2028, 0x202e), (0x2060, 0x2069), (0xfeff, 0xfeff))
MARKUP_FILE = "www/frame/boot.js"            # the card frame's own script
PROCESS_FILE = "app/engine/process.py"       # starts Anki's engine
SEAL_FILE = "app/main.py"                    # closes the room's own process
BRIDGE = "app/bridge/"                       # runs inside Anki's own Python
RULES = [
    (r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", "markup made from a string", (MARKUP_FILE,)),
    (r"(^|[^A-Za-z0-9_.])eval\s*\(|new\s+Function", "code made from a string", ()),
    (r"execute[a-z]*\s*\(\s*[rRbB]?[fF][rRbB]?[\"']", "SQL built with an f-string", ()),
    (r"execute[a-z]*\s*\(\s*(\"[^\"]*\"|'[^']*')\s*%", "SQL built with % formatting", ()),
    (r"execute[a-z]*\s*\([^)]*\.format\s*\(", "SQL built with .format", ()),
    (r"shell\s*=\s*True|os\.(system|popen|spawn|fork|exec[lv])|\bpty\.", "a shell or a forked process", ()),
    (r"\bsubprocess\b", "a started process", (PROCESS_FILE,)),
    (r"\bctypes\b", "ctypes", (SEAL_FILE,)),
    (r"\b(pickle|marshal|shelve)\b", "a module the room must not use", ()),
    (r"__import__|import_module", "a dynamic import", ()),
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
packages = {name for name in os.listdir("app") if os.path.isdir(os.path.join("app", name))}
# the room's own modules: its packages, and every file by its name (main and the rest)
packages |= {os.path.splitext(os.path.basename(p))[0] for p in files
             if p.endswith(".py") and not p.startswith("app/bridge/")}
bridge_own = {os.path.splitext(name)[0] for name in os.listdir(BRIDGE) if name.endswith(".py")}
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
        for pattern, what, allowed in RULES:
            if path not in allowed and re.search(pattern, line):
                hit(path, number, what)
        if any(low <= ord(char) <= high for char in line for low, high in INVISIBLE):
            hit(path, number, "an invisible or direction character written raw (write its escape)")
    if path.startswith("www/"):
        if not re.fullmatch(r"www/(?:[a-z0-9][a-z0-9_-]*/)*[a-z0-9][a-z0-9_-]*\.(?:js|css)", path):
            hit(path, 1, "a page file must be a lower-case .js or .css")
    if extension in HEAD:
        folder = os.path.dirname(path) if os.path.basename(path) == "__init__.py" else path
        if not lines[0].startswith("%srooms/anki/%s — " % (HEAD[extension], folder)):
            hit(path, 1, "the first line must say what the file is for: %srooms/anki/%s — ..."
                % (HEAD[extension], folder))
    if extension == ".py":
        try:
            tree = ast.parse("\n".join(lines), filename=path)
        except SyntaxError as error:
            hit(path, error.lineno or 1, "does not parse with python3 %d.%d" % sys.version_info[:2])
            continue
        inside = path.startswith(BRIDGE)
        for found in ast.walk(tree):
            if isinstance(found, ast.Import):
                names = [alias.name for alias in found.names]
            elif isinstance(found, ast.ImportFrom) and not found.level:
                names = [found.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top in sys.stdlib_module_names:
                    continue
                if inside:
                    if top != "anki" and top not in bridge_own:
                        hit(path, found.lineno, "an import that is neither standard library, "
                            "Anki's library nor the bridge's own (%s)" % top)
                elif top == "bridge":
                    if name != "bridge" and name != "bridge.frames":
                        hit(path, found.lineno, "the room's program takes only bridge.frames "
                            "from the engine's side (%s)" % name)
                elif top not in packages:
                    hit(path, found.lineno, "an import that is not standard library (%s)" % top)
            if (not inside and isinstance(found, ast.ImportFrom) and found.module == "bridge"
                    and any(alias.name != "frames" for alias in found.names)):
                hit(path, found.lineno, "the room's program takes only bridge.frames from the "
                    "engine's side")
    elif extension == ".js" and node:
        with open(path, "rb") as handle:
            mode = "--input-type=commonjs" if path == MARKUP_FILE else "--input-type=module"
            checked = subprocess.run([node, mode, "--check"], stdin=handle, capture_output=True)
        if checked.returncode != 0:
            hit(path, 1, "does not parse")

if hits:
    print("\n".join(hits))
    print("lint: %d problem(s)" % len(hits), file=sys.stderr)
    sys.exit(1)
if long_files:
    print("lint: over %d lines, no fault; is each still one thing? %s" % (LONG, ", ".join(long_files)))
print("lint: ok (%d files%s)" % (len(files), "" if node else "; node is missing, scripts not parsed"))
PY
