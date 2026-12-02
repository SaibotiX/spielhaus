#!/usr/bin/env bash
# rooms/butler/init.sh — runs before every `up`, as the server's account.
# Creates the butler's folders (Docker would create a missing bind source
# as root): data/butler and inside it door (the butler's socket
# butler.sock), tunnel (the main tunnel relay's sockets), manga (the manga
# relay's socket) and state (the guard's refused.json), each mode 700; and
# beside it data/butler.radio (the second door's socket radio.sock, for the
# World room's radio), mode 700 too. The AI room's and the manga room's
# init.sh make tunnel and manga the same way, since their relays put their
# sockets there, and the World room's makes data/butler.radio, which it
# mounts read-only. Then it applies the code hash rule: it hashes
# rooms/butler/app exactly as the butler does at start
# (app/core/codehash.py), compares the result with data/butler/.code-sha,
# and when it differs restarts the running container and records the new
# hash. Why: `up` recreates a container only when its compose
# configuration changed; the code is a read-only mount, so a change to the
# code alone would otherwise keep running the old code until the next
# restart. GET /ping on the butler's socket reports the hash it runs,
# for a comparison with the checkout's. It refuses nothing because of an
# empty key: an empty value in .env only closes that room's errands, and
# `butler rooms` shows it as "no key". It reads no secret (not even .env).
# data/ is written by containers, so every path in it is treated as
# hostile. Idempotent.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root

dir=data/butler
sha_file=$dir/.code-sha
fail() { echo "FAIL butler $*" >&2; exit 1; }

# make_dir <path>: a real directory of mode 700, never through a symlink.
make_dir() {
  local d=$1
  [[ ! -L $d ]] || fail "$d is a symlink: remove it and run up again"
  [[ ! -e $d || -d $d ]] || fail "$d is not a directory: remove it and run up again"
  mkdir -p "$d"
  chmod 700 "$d"
}
make_dir "$dir"
for sub in door tunnel manga state; do
  make_dir "$dir/$sub"
done
make_dir data/butler.radio
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi

# The code hash: the same command codehash.py documents, so the value equals
# the one the butler computes over /app at start.
code=$(cd rooms/butler && find app -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/butler/app could not be computed"

old=''
if [[ -f $sha_file && ! -L $sha_file ]]; then
  old=$(head -c 64 -- "$sha_file" || true)
fi
[[ $old == "$code" ]] && exit 0

# The code changed: restart the running butler so it loads the checkout's
# code (an errand still running is cut off and can simply be asked for
# again), then record the hash.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-butler$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-butler >/dev/null
  echo "butler: restarted the butler to load the changed code"
fi
tmp=$(mktemp -p "$dir")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' "$code" > "$tmp"
mv -T -- "$tmp" "$sha_file"
echo "butler: recorded the code hash in $sha_file"
