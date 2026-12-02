#!/usr/bin/env bash
# rooms/hub2/init.sh — runs before every `up`, as the server's account.
# Creates the hub's state directory data/hub2 (the hub makes documents/,
# tmp/ and dump/ inside it itself, mode 700, at start) and the AI link's
# directory data/link (mode 700; the AI room's init.sh makes the same one;
# the two rooms' socket files live there), and applies the
# code hash rule: it hashes the code in rooms/hub2/app and the pages in
# rooms/hub2/www exactly as the hub does at start (core/codehash.py),
# compares the result with data/hub2/.code-sha, and when it differs
# restarts the running container and records the new hash. Why: `up`
# recreates a container only when its compose configuration changed; the
# code is a read-only mount, so a change to the code alone would otherwise
# keep running the old code until the next restart. data/ is written by
# containers, so every path in it is treated as hostile. Idempotent; reads
# no secret value except to check that the two hub variables are not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/hub2
sha_file=$dir/.code-sha
fail() { echo "FAIL hub2 $*" >&2; exit 1; }

# The hub refuses to start without these (it would restart forever).
[[ -n ${HUB2_PASSWORD:-} ]] || fail "HUB2_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${HUB2_API_KEY:-} ]] || fail "HUB2_API_KEY is empty (run bin/spielhaus secrets init)"

# The bind-mount source (Docker would create a missing one as root).
[[ ! -L $dir ]] || fail "$dir is a symlink: remove it and run up again"
mkdir -p "$dir"
link_dir=data/link
[[ ! -L $link_dir ]] || fail "$link_dir is a symlink: remove it and run up again"
mkdir -p "$link_dir"
[[ -d $link_dir && ! -L $link_dir ]] || fail "$link_dir is not a directory: remove it and run up again"
chmod 700 "$link_dir"
if [[ -L $sha_file ]]; then
  :                                   # never read through a symlink; mv -T below replaces the link itself
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi

# The code hash: the same command core/codehash.py documents, so the value
# equals the one the hub computes over /app and /www at start.
code=$(cd rooms/hub2 && find app www -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/hub2/app and rooms/hub2/www could not be computed"

old=''
if [[ -f $sha_file && ! -L $sha_file ]]; then
  old=$(head -c 64 -- "$sha_file" || true)
fi
[[ $old == "$code" ]] && exit 0

# The code changed: restart the running hub so it loads the checkout's code
# (a restart ends no login: sessions live in hub.db), then record the hash.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-hub2$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-hub2 >/dev/null
  echo "hub2: restarted the hub to load the changed code"
fi
tmp=$(mktemp -p "$dir")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' "$code" > "$tmp"
mv -T -- "$tmp" "$sha_file"
echo "hub2: recorded the code hash in $sha_file"
