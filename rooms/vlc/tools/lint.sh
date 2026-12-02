#!/usr/bin/env bash
# rooms/vlc/tools/lint.sh — the VLC room's lint: what must hold of every file
# of the room's own code, checked without running any of it.
#
#   bash rooms/vlc/tools/lint.sh
#
# It reads rooms/vlc/app and rooms/vlc/www (skipping __pycache__) and
# refuses:
#   - markup made from strings in the page (innerHTML and its kin), and code
#     made from a string (eval, new Function): the page shows the names of
#     folders and films and the words of subtitles, always as text
#   - SQL built from strings in an execute call, a shell, serialising
#     modules, a dynamic Python import
#   - a started process anywhere but in the one file that starts VLC
#     (app/engine/process.py), and ctypes anywhere but in main.py (which
#     closes the room's own process with it)
#   - a Python import that is neither standard library nor the room's own
#   - a Python file that does not parse, a page file that is not a
#     lower-case .js or .css (the server refuses to start on one; a licence
#     text named LICENSE-* is kept beside its data and never served), and a
#     module that does not parse (when node is on this machine)
#   - a file that does not begin by saying what it is for
#     (`rooms/vlc/<path> — ...`)
#   - an invisible or direction-changing character written raw (it hides or
#     reorders what a reader sees; a string that needs one names it by its
#     escape)
#   - in a page module, a property that has the name of a method of the same
#     file (`this.way = ...` beside `way(...) {`): the property hides the
#     method, and the call of it fails only when somebody presses the button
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
PROCESS_FILE = "app/engine/process.py"       # starts VLC
SEAL_FILE = "app/main.py"                    # closes the room's own process
RULES = [
    (r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", "markup made from a string", ()),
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
HEAD = {".py": "# ", ".js": "// ", ".css": "/* ", ".lua": "-- "}
# a method of a class as the room's modules write one, and what is made a property of `this`
METHOD = re.compile(r"^  (?:async |get |set |static )?([A-Za-z_$][\w$]*)\([^)]*\) \{$")
PROPERTY = re.compile(r"\bthis\.([A-Za-z_$][\w$]*)\s*=(?!=)")
PROPERTIES = re.compile(r"Object\.assign\(this,\s*\{([^}]*)\}")
hits = []
long_files = []


def hit(path, line, what):
    hits.append("%s:%d: %s" % (path, line, what))


files = []
for root in ("app", "www"):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        # a licence text beside third-party data (www/player/LICENSE-presets.txt) is not code
        files += [os.path.join(current, n) for n in sorted(names)
                  if not n.endswith(".pyc") and not n.startswith("LICENSE-")]
# the room's own modules: its packages, and every file by its name (main)
packages = {name for name in os.listdir("app") if os.path.isdir(os.path.join("app", name))}
packages |= {os.path.splitext(os.path.basename(p))[0] for p in files if p.endswith(".py")}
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
    elif extension not in HEAD:
        hit(path, 1, "a file of the room's program is Python, or the one script that runs inside VLC")
    if extension in HEAD:
        folder = os.path.dirname(path) if os.path.basename(path) == "__init__.py" else path
        if not lines[0].startswith("%srooms/vlc/%s \u2014 " % (HEAD[extension], folder)):
            hit(path, 1, "the first line must say what the file is for: %srooms/vlc/%s \u2014 ..."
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
                if top not in sys.stdlib_module_names and top not in packages:
                    hit(path, found.lineno, "an import that is not standard library (%s)" % top)
    elif extension == ".js":
        methods = {found.group(1) for found in map(METHOD.match, lines) if found} - {"constructor"}
        for number, line in enumerate(lines, 1):
            named = PROPERTY.findall(line) + [name for inside in PROPERTIES.findall(line)
                                              for name in re.findall(r"([A-Za-z_$][\w$]*)\s*(?:[:,]|$)", inside)]
            for name in named:
                if name in methods:
                    hit(path, number, "the property %s hides the method %s() of this file" % (name, name))
        if node:
            with open(path, "rb") as handle:
                checked = subprocess.run([node, "--input-type=module", "--check"], stdin=handle,
                                         capture_output=True)
            if checked.returncode != 0:
                hit(path, 1, "does not parse as a module")

if hits:
    print("\n".join(hits))
    print("lint: %d problem(s)" % len(hits), file=sys.stderr)
    sys.exit(1)
if long_files:
    print("lint: over %d lines, no fault; is each still one thing? %s" % (LONG, ", ".join(long_files)))
print("lint: ok (%d files%s)" % (len(files), "" if node else "; node is missing, modules not parsed"))
PY
