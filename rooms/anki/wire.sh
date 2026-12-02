#!/usr/bin/env bash
# rooms/anki/wire.sh — runs after every `up`, once the room is healthy.
# The room's password and key come from .env at every start, so there is no
# user to create. Four steps, in this order:
#   1. wait for /anki/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. say what the room holds, as notes: which Anki was unpacked (or that
#      none was handed in yet), how large the collection is, whether the
#      room is signed in to AnkiWeb, and whether cards may run their own
#      scripts. A room without Anki is not a failure of wiring: its pages
#      say what is missing;
#   4. the login line for `bin/spielhaus secrets show` and the marker
#      data/anki/.wired.
# There is no `--rotate` branch: both values are read at every start
# (room.json rotate.env). Idempotent. No secret is ever printed or put on a
# command line: the password reaches curl on stdin, the key and the session
# cookie through header files (-H @<(...)). The notes hold counts and
# states, never a deck's name, a card or the AnkiWeb account.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/anki"        # the service door: no identity header
marker="data/anki/.wired"
fail() { echo "FAIL anki $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${ANKI_API_KEY:-}") "$@" || true; }

# 1. Wait until /anki/ping answers 200 through Caddy (max 120 s). 000,
# Caddy's 5xx (room not up) and its fallback 404 (route not loaded) do not count.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and an anki_session cookie.
head=$(printf '%s' "${ANKI_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *anki_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303)"
[[ $cookie == anki_session=?* ]] || fail "login with the .env password set no anki_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# 3. What the room holds (through the key: states and counts only). The
# engine needs a moment after a start: ask until it is past "starting".
state=starting
for _ in $(seq 1 30); do
  answer=$(kcurl -s -m 30 -w '\n%{http_code}' "$base/api/state")
  code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
  [[ $code == 200 ]] || fail "GET /anki/api/state with ANKI_API_KEY answered HTTP ${code:-000} (want 200)"
  state=$(jq -r '.engine // ""' <<<"$body" 2>/dev/null || true)
  [[ $state == starting ]] || break
  sleep 2
done
case $state in
  ready)
    echo "anki: Anki $(jq -r '.version // "?"' <<<"$body") runs"
    if [[ -n $(jq -r '.failure // ""' <<<"$body") ]]; then
      echo "anki: note: the collection could not be opened; the room's pages say why"
    else
      echo "anki: the collection holds $(jq -r '"\(.collection.notes // "?") note(s), \(.collection.cards // "?") card(s) in \(.collection.decks // "?") deck(s)"' <<<"$body")"
    fi
    if [[ $(jq -r '.sync.signed_in // false' <<<"$body") == true ]]; then
      echo "anki: signed in to AnkiWeb$([[ $(jq -r '.sync.full // false' <<<"$body") == false ]] || echo '; the two sides wait for a choice on the Sync screen')"
    else
      echo "anki: note: not signed in to AnkiWeb yet (the room's Sync screen)"
    fi
    echo "anki: cards' own scripts are $([[ $(jq -r '.scripts // false' <<<"$body") == true ]] && echo 'allowed on the Files screen' || echo 'held back (the switch on the Files screen)')"
    [[ $(jq -r '.pages // false' <<<"$body") == true ]] \
      || echo "anki: note: this build's own pages (deck options, statistics, card history) have another shape than the room knows and are switched off"
    ;;
  missing)
    echo "anki: note: Anki itself is not there yet: hand its archive in from your workstation (rooms/anki/tools/handin.sh <archive>), then bin/spielhaus up anki";;
  *)
    echo "anki: note: Anki's engine is not running (state: ${state:-unknown}); the room starts it again by itself";;
esac
unset answer body

# 4. One line per login, consumed by `bin/spielhaus secrets show` (names
# only; the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL anki https://<host>:8444/anki/ - ANKI_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
