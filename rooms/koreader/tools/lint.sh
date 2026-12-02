#!/usr/bin/env bash
# rooms/koreader/tools/lint.sh — the KOReader room's code lint (one lint per
# own-code room, never shared).
#
# Scans rooms/koreader/app and rooms/koreader/www (the bridge patch
# app/bridge/*.lua included, skipping __pycache__ and *.pyc) and
# refuses: innerHTML, outerHTML, insertAdjacentHTML, document.write, eval(,
# new Function, SQL built with an f-string, a % format or .format inside
# execute, shell=True, the serialising modules (pickle, marshal, shelve),
# the dynamic import (__import__, import_module), an import of a module
# Python 3.13 (or 3.12) removed, an import that is neither standard library
# (this python3's sys.stdlib_module_names) nor one of the room's own
# modules, and an invisible or direction-changing character written raw
# into a file (it hides or reorders what a reader sees; a string that needs
# one names it by its escape). The process-starting module is refused everywhere except in the one module
# that must start a process, KOReader itself (PROCESS_FILES); os.exec* and
# its kin are refused everywhere. It also checks that every Python file
# parses with this python3. Prints `file:line: <what>` for every hit and
# exits 1, else prints one `lint: ok (<n> files)` line. Run on the host
# checkout or a local machine; tools/ is never mounted into the container.
#   bash rooms/koreader/tools/lint.sh
#
# No file is refused for its length: a file is for one thing, however long
# that thing is. Files over 700 lines are named in a line before the last
# one, as a question and never as a hit: is each still one thing? "Yes" is
# a full answer; three things in one file are three files.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
cd "$room"

if ! command -v python3 >/dev/null 2>&1; then
	echo "lint: python3 is missing (install Python 3)" >&2
	exit 2
fi

# The one module that starts a process: KOReader itself.
PROCESS_FILES=" app/reader/process.py "

# The files in scope, NUL-separated, relative to rooms/koreader.
mapfile -d '' files < <(find app www -name __pycache__ -prune \
	-o -type f ! -name '*.pyc' -print0 | LC_ALL=C sort -z)

hits=0

# grep_rule <extended regex> <what> [<allowed files>]: report every
# matching line outside the allowed files (a space-separated list).
grep_rule() {
	local pattern="$1" what="$2" allowed="${3:-}" line file
	while IFS= read -r line; do
		[ -n "$line" ] || continue
		# grep prints file:line:text; keep file:line and say what it is.
		file=$(printf '%s' "$line" | cut -d: -f1)
		case "$allowed" in *" $file "*) continue ;; esac
		printf '%s: %s\n' "$(printf '%s' "$line" | cut -d: -f1,2)" "$what"
		hits=$((hits + 1))
	done < <(grep -I -n -H -E -e "$pattern" -- "${files[@]}" || true)
}

if [ "${#files[@]}" -eq 0 ]; then
	echo "lint: no files under rooms/koreader/app and rooms/koreader/www" >&2
	exit 2
fi

grep_rule 'innerHTML' 'innerHTML'
grep_rule 'outerHTML|insertAdjacentHTML|document\.write' 'markup written from script'
grep_rule '(^|[^A-Za-z0-9_])eval[[:space:]]*\(' 'eval('
grep_rule 'new[[:space:]]+Function' 'new Function'
grep_rule 'execute[a-z]*[[:space:]]*\([[:space:]]*[rRbB]?[fF][rRbB]?["'"'"']' 'SQL built with an f-string'
grep_rule 'execute[a-z]*[[:space:]]*\([[:space:]]*"[^"]*%' 'SQL built with % formatting'
grep_rule "execute[a-z]*[[:space:]]*\\([[:space:]]*'[^']*%" 'SQL built with % formatting'
grep_rule 'execute[a-z]*[[:space:]]*\([^)]*\.format[[:space:]]*\(' 'SQL built with .format'
grep_rule 'shell[[:space:]]*=[[:space:]]*True' 'shell=True'
grep_rule 'subprocess' 'subprocess outside the process modules' "$PROCESS_FILES"
grep_rule 'os\.exec[lv]' 'os.exec'
grep_rule 'os\.system|os\.popen|os\.spawn|os\.fork|pty\.fork' 'os.system and kin'
grep_rule 'pickle' 'pickle'
grep_rule 'marshal' 'marshal'
grep_rule 'shelve' 'shelve'
grep_rule '__import__|import_module' 'dynamic import'

# No file is refused for its length. The ones over LONG lines are named
# before the last line, as a question: is each still one thing?
LONG=700
long=""
for f in "${files[@]}"; do
	n=$(wc -l <"$f")
	if [ "$n" -gt "$LONG" ]; then
		long="$long $f ($n)"
	fi
done

# No invisible or direction-changing character written raw: the C1 controls,
# the zero-width and direction marks, the line and paragraph separators, the
# word joiner and its kin, the byte order mark. A file that is not text is
# skipped, as the rules above skip it.
inv_out="$(python3 -I -S - "${files[@]}" <<'PY'
import sys

RANGES = ((0x80, 0x9f), (0x200b, 0x200f), (0x2028, 0x202e), (0x2060, 0x2069), (0xfeff, 0xfeff))
for path in sys.argv[1:]:
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
    except (OSError, UnicodeDecodeError):
        continue
    for number, line in enumerate(lines, 1):
        if any(low <= ord(char) <= high for char in line for low, high in RANGES):
            print("%s:%d: an invisible or direction character written raw (write its escape)"
                  % (path, number))
PY
)"
if [ -n "$inv_out" ]; then
	printf '%s\n' "$inv_out"
	hits=$((hits + $(printf '%s\n' "$inv_out" | wc -l)))
fi

# The Python part: syntax with this interpreter, removed and foreign
# imports. It prints the same file:line: <what> form.
py_files=()
for f in "${files[@]}"; do
	case "$f" in *.py) py_files+=("$f") ;; esac
done

if [ "${#py_files[@]}" -gt 0 ]; then
	py_out="$(python3 -I -S - "${py_files[@]}" <<'PY'
import ast
import os
import sys

REMOVED = {
    # Python 3.13 (PEP 594) and lib2to3
    "aifc", "audioop", "cgi", "cgitb", "chunk", "crypt", "imghdr",
    "mailcap", "msilib", "nis", "nntplib", "ossaudiodev", "pipes",
    "sndhdr", "spwd", "sunau", "telnetlib", "uu", "xdrlib", "lib2to3",
    # Python 3.12
    "distutils", "imp", "asynchat", "asyncore", "smtpd",
}
# No import outside the standard library is allowed in this room.
FOREIGN = set()
paths = sys.argv[1:]
own = {os.path.splitext(os.path.basename(p))[0] for p in paths}
# the room's packages: every folder of app/ that holds an __init__.py
own |= {os.path.basename(os.path.dirname(p)) for p in paths
        if os.path.basename(p) == "__init__.py"}
stdlib = set(sys.stdlib_module_names)
for path in paths:
    with open(path, "rb") as handle:
        source = handle.read()
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as error:
        print("%s:%s: does not parse with python3 %d.%d"
              % (path, error.lineno or 0, *sys.version_info[:2]))
        continue
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                continue
            names = [node.module or ""]
        for name in names:
            top = name.split(".")[0]
            if top in REMOVED:
                print("%s:%d: import of a removed module (%s)"
                      % (path, node.lineno, top))
            elif top not in stdlib and top not in own and (path, top) not in FOREIGN:
                print("%s:%d: import that is not standard library (%s)"
                      % (path, node.lineno, top))
PY
)"
	if [ -n "$py_out" ]; then
		printf '%s\n' "$py_out"
		hits=$((hits + $(printf '%s\n' "$py_out" | wc -l)))
	fi
fi

if [ "$hits" -gt 0 ]; then
	echo "lint: $hits problem(s)" >&2
	exit 1
fi
if [ -n "$long" ]; then
	echo "lint: over $LONG lines, no fault; is each still one thing?$long"
fi
echo "lint: ok (${#files[@]} files)"
