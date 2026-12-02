#!/usr/bin/env bash
# rooms/butler/tools/lint.sh — the butler's code lint (the AI room's lint
# narrowed to this room, copied, never shared: one lint per own-code room).
#
# Scans rooms/butler/app (skipping __pycache__ and *.pyc; it holds Python
# only) and refuses: eval(, shell=True, the process-starting module and
# os.exec* (the butler starts no process), the serialising modules
# (pickle, marshal, shelve), the dynamic import (__import__,
# import_module), an import of a module Python 3.13 (or 3.12) removed, an
# import that is neither standard library (this python3's
# sys.stdlib_module_names) nor one of the room's own modules, and an
# invisible or direction-changing character written raw
# into a file (it hides or reorders what a reader sees; a string that needs
# one names it by its escape). It also checks that every Python file parses
# with this python3. Prints `file:line: <what>` for every hit and exits 1,
# else prints one `lint: ok (<n> files)` line. Run it on the host checkout
# or a local machine; tools/ is never mounted into the container.
#   bash rooms/butler/tools/lint.sh
# After it, tools/wiring.py checks what a lint cannot see: how the modules
# fit together (missing imports, calls that do not fit a signature).
#   python3 rooms/butler/tools/wiring.py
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

# The butler starts no process.
PROCESS_FILES=" "
EXEC_FILES=" "

# The files in scope, NUL-separated, relative to rooms/butler.
mapfile -d '' files < <(find app -name __pycache__ -prune \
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
	echo "lint: no files under rooms/butler/app" >&2
	exit 2
fi

grep_rule '(^|[^A-Za-z0-9_])eval[[:space:]]*\(' 'eval('
grep_rule 'shell[[:space:]]*=[[:space:]]*True' 'shell=True'
grep_rule 'subprocess' 'the process-starting module' "$PROCESS_FILES"
grep_rule 'os\.exec[lv]' 'os.exec' "$EXEC_FILES"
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
FOREIGN = set()      # the butler imports nothing outside the standard library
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
