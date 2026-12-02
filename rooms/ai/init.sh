#!/usr/bin/env bash
# rooms/ai/init.sh — runs before every `up`, as the server's account.
# Refuses to start the room when a value it cannot run without is empty
# (the room would restart forever, or could never fetch Claude Code),
# creates the state directory data/ai (Docker would create a missing bind
# source as root; the room makes its own folders inside it) and the link
# directory data/link (mode 700, shared with the hub, whose init.sh makes it
# too: the room's socket ai.sock and the hub's hub.sock live there), the
# jobs door's directory data/ai.jobs (mode 700: the socket jobs.sock, on
# which only the job API answers; the World room mounts it read-only), the
# butler's folders data/butler, data/butler/door (the butler's socket, which
# the room mounts read-only) and data/butler/tunnel (the relay's socket
# files, which the room never mounts), all mode 700, and applies the code
# hash rule: it hashes rooms/ai/app, rooms/ai/www and
# rooms/ai/framework exactly as the room does at start (app/core/
# codehash.py), compares the result with data/ai/.code-sha, and when it
# differs restarts the running containers (the room and its relay
# spielhaus-ai-relay, whose code is app/relay) and records the new hash. Why:
# `up` recreates a container only when its compose configuration changed;
# the code is a read-only mount, so a change to the code alone would
# otherwise keep running the old code until the next restart.
# /ai/ping reports the hash of the code the running room runs, so it can be
# compared with the checkout's. init.sh never fetches anything: the host
# never talks through the tunnel; wire.sh asks the room to fetch Claude Code. data/ is written
# by containers, so every path in it is treated as hostile. Idempotent;
# reads no secret value except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/ai
sha_file=$dir/.code-sha
fail() { echo "FAIL ai $*" >&2; exit 1; }

[[ -n ${AI_PASSWORD:-} ]] || fail "AI_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${AI_API_KEY:-} ]] || fail "AI_API_KEY is empty (run bin/spielhaus secrets init)"
for name in AI_CLAUDE_VERSION AI_CLAUDE_URL AI_CLAUDE_SHA256; do
  [[ -n ${!name:-} ]] || fail "$name is empty (run bin/spielhaus secrets init: it writes the .env.example default)"
done
[[ ${AI_CLAUDE_VERSION} =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "AI_CLAUDE_VERSION must look like 2.1.325"
[[ ${AI_CLAUDE_SHA256,,} =~ ^[0-9a-f]{64}$ ]] || fail "AI_CLAUDE_SHA256 must be 64 hex characters"
[[ ${AI_CLAUDE_URL} == "https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/-/claude-code-linux-x64-${AI_CLAUDE_VERSION}.tgz" ]] ||
  fail "AI_CLAUDE_URL is not the npm package of AI_CLAUDE_VERSION (change the three AI_CLAUDE lines together)"
# The PDF helper's pin is optional, but both of its lines or neither.
if [[ -n ${AI_PYMUPDF_URL:-} || -n ${AI_PYMUPDF_SHA256:-} ]]; then
  [[ -n ${AI_PYMUPDF_URL:-} && ${AI_PYMUPDF_SHA256:-} =~ ^[0-9a-fA-F]{64}$ ]] ||
    fail "AI_PYMUPDF_URL and AI_PYMUPDF_SHA256 go together (both set, or both empty)"
fi

# The bind-mount source, never through a symlink.
[[ ! -L $dir ]] || fail "$dir is a symlink: remove it and run up again"
mkdir -p "$dir"
chmod 700 "$dir"
# The link directory, the jobs door's directory and the butler's folders, the
# same rules (the hub's, the World room's and the butler's init.sh do the
# same for theirs).
for link in data/link data/ai.jobs data/butler data/butler/door data/butler/tunnel; do
  [[ ! -L $link ]] || fail "$link is a symlink: remove it and run up again"
  [[ ! -e $link || -d $link ]] || fail "$link is not a directory: remove it and run up again"
  mkdir -p "$link"
  chmod 700 "$link"
done
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi

# The code hash: the same command codehash.py documents, so the value equals
# the one the room computes over /app, /www and /framework at start.
code=$(cd rooms/ai && find app www framework -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/ai could not be computed"

old=''
if [[ -f $sha_file && ! -L $sha_file ]]; then
  old=$(head -c 64 -- "$sha_file" || true)
fi
[[ $old == "$code" ]] && exit 0

# The code changed: restart the running room so it loads the checkout's code
# (a restart ends no login: sessions live in ai.db; a job or a workflow run
# still going is lost, and terminal sessions end), then record the hash.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-ai$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-ai >/dev/null
  echo "ai: restarted the room to load the changed code"
fi
# The relay's code is part of app/ too (app/relay/relay.py).
if [[ -n $(docker ps -q --filter 'name=^spielhaus-ai-relay$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-ai-relay >/dev/null
  echo "ai: restarted the relay to load the changed code"
fi
tmp=$(mktemp -p "$dir")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' "$code" > "$tmp"
mv -T -- "$tmp" "$sha_file"
echo "ai: recorded the code hash in $sha_file"
