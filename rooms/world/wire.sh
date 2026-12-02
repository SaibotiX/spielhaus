#!/usr/bin/env bash
# rooms/world/wire.sh — runs after every `up`, once the room is healthy.
# The room's password and key come from .env at every start, so there is no
# user to create. Four steps, in this order:
#   1. wait for /world/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. say what the room has, as notes: whether it can read Japanese yet
#      (the language files and the dictionaries), how many Japanese e-books
#      and how many songs for the radio the library holds, and whether the
#      AI room can be asked. A room
#      without them is not a failure of wiring: its options say what is
#      missing;
#   4. the login line for `bin/spielhaus secrets show` and the marker
#      data/world/.wired.
# There is no `--rotate` branch: both values are read at every start
# (room.json rotate.env). Idempotent. No secret is ever printed or put on a
# command line: the password reaches curl on stdin, the key and the session
# cookie through header files (-H @<(...)). The notes hold counts and
# states, never a title from the library.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/world"       # the service door: no identity header
marker="data/world/.wired"
fail() { echo "FAIL world $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${WORLD_API_KEY:-}") "$@" || true; }

# 1. Wait until /world/ping answers 200 through Caddy (max 120 s). 000,
# Caddy's 5xx (room not up) and its fallback 404 (route not loaded) do not count.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and a world_session cookie.
head=$(printf '%s' "${WORLD_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *world_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303; README, \"When something is wrong\")"
[[ $cookie == world_session=?* ]] || fail "login with the .env password set no world_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# 3. What the room has (through the key: states and counts only).
answer=$(kcurl -s -m 60 -w '\n%{http_code}' "$base/api/ebooks")
code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
[[ $code == 200 ]] || fail "GET /world/api/ebooks with WORLD_API_KEY answered HTTP ${code:-000} (want 200)"
echo "world: the library holds $(jq -r '.ebooks | length' <<<"$body" 2>/dev/null || echo an unknown number of) Japanese e-book(s)"
if [[ -f data/world.language/PIN && ! -L data/world.language/PIN ]]; then
  echo "world: the language files are in place"
else
  echo "world: note: the language files were not handed in yet (rooms/world/tools/handin.sh language <folder>), so no words can be gathered"
fi
if [[ -z $(find data/world.hand/dict -mindepth 1 -maxdepth 1 -type d 2>/dev/null | head -1) ]]; then
  echo "world: note: no dictionary was handed in yet (rooms/world/tools/handin.sh dict <folder>), so no words can be gathered"
fi
answer=$(kcurl -s -m 60 "$base/api/radio")
echo "world: the radio finds $(jq -r '.library.songs' <<<"$answer" 2>/dev/null || echo an unknown number of) song(s) in the house's music"
if [[ $(jq -r '.wishes.sentence' <<<"$answer" 2>/dev/null || true) == *"cannot be fetched"* ]]; then
  echo "world: note: the radio's wishes choose from the house's music only: nobody listens on data/butler.radio/radio.sock (bin/spielhaus up butler)"
fi
answer=$(kcurl -s -m 20 "$base/api/state")
if [[ $(jq -r '.ai.available' <<<"$answer" 2>/dev/null || echo false) == true ]]; then
  echo "world: the AI room can be asked"
else
  echo "world: note: the AI room cannot be reached (nobody listens on data/ai.jobs/jobs.sock; bin/spielhaus up ai): duels take their words from the chosen book alone, and a reading counts without questions"
fi
unset answer body

# 4. One line per login, consumed by `bin/spielhaus secrets show` (names
# only; the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL world https://<host>:8444/world/ - WORLD_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
