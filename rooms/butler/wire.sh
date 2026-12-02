#!/usr/bin/env bash
# rooms/butler/wire.sh — runs after every `up`, once the butler is healthy.
# The butler has no login and no user to create: the rooms' keys come from
# .env at every start. The host talks to it the way the AI room does,
# through its socket file data/butler/door/butler.sock (curl
# --unix-socket). Three steps:
#   1. wait until GET /ping answers "ok": true (at most 60 s);
#   2. ask the errand `rooms` and print how many rooms are ready, and which
#      are not, with their state word. A room whose container runs but
#      whose key is missing or was refused is a WARN line: the butler then
#      needs `bin/spielhaus up butler` (after `secrets init` for an empty
#      value) to read the new value;
#   3. the marker data/butler/.wired.
# There is no CREDENTIAL line (the room has no login) and no `--rotate`
# branch. Idempotent. It reads no secret (not even .env) and prints only
# room names, state words and counts: never a key, an address or a title.
set -euo pipefail
cd "$(dirname "$0")/../.."
sock="data/butler/door/butler.sock"
marker="data/butler/.wired"
fail() { echo "FAIL butler $*" >&2; exit 1; }
# door_ok: the socket is a socket and not a link (data/ is hostile)
door_ok() { [[ -S $sock && ! -L $sock && -d data/butler/door && ! -L data/butler/door ]]; }
# bcurl <seconds> <curl args...>: a request through the door; never aborts
bcurl() { local t=$1; shift; curl -s -m "$t" --unix-socket "$sock" "$@" || true; }
# running <room>: its container spielhaus-<room> is running
running() { [[ -n $(docker ps -q --filter "name=^spielhaus-$1\$" 2>/dev/null || true) ]]; }

# 1. Wait until /ping says ok (at most 60 s).
ok=''
start=$SECONDS
while ((SECONDS - start < 60)); do
  if door_ok; then
    ok=$(bcurl 10 http://butler/ping | jq -r '.ok // empty' 2>/dev/null || true)
    [[ $ok == true ]] && break
  fi
  sleep 2
done
door_ok || fail "data/butler/door/butler.sock is missing, a link or not a socket after 60 s (docker logs spielhaus-butler says why)"
[[ $ok == true ]] || fail "the butler's /ping did not answer ok within 60 s (README, When something is wrong)"

# 2. Which rooms are ready. Room names and state words only, and those
# reduced to lowercase letters and spaces whatever the answer holds.
answer=$(bcurl 60 -H 'Content-Type: application/json' --data-binary '{"op":"rooms"}' http://butler/call)
jq -e '.ok == true and (.result.rooms | type) == "array"' >/dev/null 2>&1 <<<"$answer" ||
  fail "the errand rooms did not answer ok (docker logs spielhaus-butler)"
rows=$(jq -r '.result.rooms[] | [((.room // "") | tostring | gsub("[^a-z]"; "")),
                                 ((.state // "") | tostring | gsub("[^a-z ]"; ""))] | @tsv' <<<"$answer" 2>/dev/null || true)
unset answer
total=0; ready=0; others=()
while IFS=$'\t' read -r room state; do
  [[ -n $room ]] || continue
  total=$((total + 1))
  if [[ $state == ready ]]; then
    ready=$((ready + 1))
    continue
  fi
  others+=("$room (${state:-unknown})")
  case $state in
    "key refused")
      running "$room" && echo "WARN butler $room: the room refused the butler's key or password (after a rotation run bin/spielhaus up butler)" ;;
    "no key")
      running "$room" && echo "WARN butler $room: the butler has no key for this room (the value in .env is empty: bin/spielhaus secrets init, then bin/spielhaus up butler)" ;;
  esac
done <<<"$rows"
echo "butler: rooms ready: $ready of $total"
if ((${#others[@]})); then
  list=$(printf '%s, ' "${others[@]}")
  echo "butler: note: not ready: ${list%, }"
fi

# 3. Reached only when everything above succeeded (set -e).
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
