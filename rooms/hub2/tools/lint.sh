#!/usr/bin/env bash
# rooms/hub2/tools/lint.sh — the hub's code lint.
#
# Scans rooms/hub2/app and rooms/hub2/www (outside the vendored www/pdfjs/
# and www/xterm/ and skipping __pycache__; www/pemacs is the hub's own
# code and is linted) and refuses: innerHTML and markup written from
# script, eval(, new Function, SQL built with an f-string, a % format or
# .format inside execute, shell=True, the process-spawning and serialising
# modules, os.system and kin, a dynamic import, an import of a module Python 3.13
# (or 3.12) removed, and any import that is neither standard library
# (this python3's sys.stdlib_module_names) nor one of the hub's own
# modules: a top-level module of app/, or a package of app/
# (a folder with __init__.py, imported package-qualified as
# `from core import web` or `import cal.entries`). It also checks that
# every Python file parses with this python3, and refuses an invisible or
# direction-changing character written raw into a file (it hides or
# reorders what a reader sees; a string that needs one names it by its
# escape). Prints `file:line: <what>` for every hit and exits 1, else
# prints one `lint: ok (<n> files)` line.
# Run on the host checkout or a local machine; tools/ is never mounted.
#   bash rooms/hub2/tools/lint.sh
#
# No file is refused for its length: a file is for one thing, however long
# that thing is. Files over 700 lines are named in a line before the last
# one, as a question and never as a hit: is each still one thing? "Yes" is
# a full answer; three things in one file are three files.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
hub="$(dirname "$here")"
cd "$hub"

if ! command -v python3 >/dev/null 2>&1; then
	echo "lint: python3 is missing (install Python 3)" >&2
	exit 2
fi

# The files in scope, NUL-separated, relative to rooms/hub2.
mapfile -d '' files < <(find app www \
	\( -path www/pdfjs -o -path www/xterm -o -name __pycache__ \) -prune \
	-o -type f ! -name '*.pyc' -print0 | LC_ALL=C sort -z)

hits=0

# grep_rule <extended regex> <what>: report every matching line.
grep_rule() {
	local pattern="$1" what="$2" line
	while IFS= read -r line; do
		[ -n "$line" ] || continue
		# grep prints file:line:text; keep file:line and say what it is.
		printf '%s: %s\n' "$(printf '%s' "$line" | cut -d: -f1,2)" "$what"
		hits=$((hits + 1))
	done < <(grep -I -n -H -E -e "$pattern" -- "${files[@]}" || true)
}

grep_rule 'innerHTML' 'innerHTML'
grep_rule 'outerHTML|insertAdjacentHTML|document\.write' 'markup written from script'
grep_rule '(^|[^A-Za-z0-9_])eval[[:space:]]*\(' 'eval('
grep_rule 'new[[:space:]]+Function' 'new Function'
grep_rule 'execute[a-z]*[[:space:]]*\([[:space:]]*[rRbB]?[fF][rRbB]?["'"'"']' 'SQL built with an f-string'
grep_rule 'execute[a-z]*[[:space:]]*\([[:space:]]*"[^"]*%' 'SQL built with % formatting'
grep_rule "execute[a-z]*[[:space:]]*\\([[:space:]]*'[^']*%" 'SQL built with % formatting'
grep_rule 'execute[a-z]*[[:space:]]*\([^)]*\.format[[:space:]]*\(' 'SQL built with .format'
grep_rule 'shell[[:space:]]*=[[:space:]]*True' 'shell=True'
grep_rule 'subprocess' 'subprocess'
grep_rule 'os\.system|os\.popen|os\.exec[lv]|os\.spawn' 'os.system and kin'
grep_rule 'pickle' 'pickle'
grep_rule 'marshal' 'marshal'
grep_rule '__import__|import_module' 'dynamic import'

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
paths = sys.argv[1:]
# The hub's own top-level names: the modules directly under app/ and
# the packages of app/ (folders with an __init__.py).
own = set()
for path in paths:
    parts = path.split("/")
    if len(parts) == 2:
        own.add(os.path.splitext(parts[-1])[0])
    if len(parts) == 3 and parts[2] == "__init__.py":
        own.add(parts[1])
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
            elif top not in stdlib and top not in own:
                print("%s:%d: import that is not standard library (%s)"
                      % (path, node.lineno, top))
PY
)"
	if [ -n "$py_out" ]; then
		printf '%s\n' "$py_out"
		hits=$((hits + $(printf '%s\n' "$py_out" | wc -l)))
	fi
fi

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

if [ "$hits" -gt 0 ]; then
	echo "lint: $hits problem(s)" >&2
	exit 1
fi
if [ -n "$long" ]; then
	echo "lint: over $LONG lines, no fault; is each still one thing?$long"
fi
echo "lint: ok (${#files[@]} files)"
