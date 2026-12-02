#!/usr/bin/env bash
# rooms/koreader/wire.sh — runs after every `up`, once the room is healthy.
# The room's password and key come from .env at every start, so there is no
# user to create. Four steps, in this order:
#   1. wait for /koreader/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. say what the room holds, as notes: which KOReader was unpacked (or
#      that none was handed in yet), and how many plugins, dictionaries and
#      fonts were handed in. A room without KOReader is not a failure of
#      wiring: its page says what is missing;
#   4. the login line for `bin/spielhaus secrets show` and the marker
#      data/koreader/.wired.
# There is no `--rotate` branch: both values are read at every start
# (room.json rotate.env). Idempotent. No secret is ever printed or put on a
# command line: the password reaches curl on stdin, the key and the session
# cookie through header files (-H @<(...)). The notes hold counts and the
# build's version, never a name from the library.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/koreader"    # the service door: no identity header
marker="data/koreader/.wired"
fail() { echo "FAIL koreader $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${KOREADER_API_KEY:-}") "$@" || true; }

# 1. Wait until /koreader/ping answers 200 through Caddy (max 120 s). 000,
# Caddy's 5xx (room not up) and its fallback 404 (route not loaded) do not count.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and a koreader_session cookie.
head=$(printf '%s' "${KOREADER_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *koreader_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303)"
[[ $cookie == koreader_session=?* ]] || fail "login with the .env password set no koreader_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# 3. What the room holds (the key's status: states, the pin and counts).
answer=$(kcurl -s -m 20 -w '\n%{http_code}' "$base/api/status")
code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
[[ $code == 200 ]] || fail "GET /koreader/api/status with KOREADER_API_KEY answered HTTP ${code:-000} (want 200)"
state=$(jq -r '.state // ""' <<<"$body" 2>/dev/null || true)
version=$(jq -r '.pin.version // ""' <<<"$body" 2>/dev/null || true)
if [[ $state == missing || -z $version ]]; then
  echo "koreader: note: KOReader itself is not there yet: hand its archive in from your workstation (rooms/koreader/tools/handin.sh app <archive>), then bin/spielhaus up koreader"
else
  echo "koreader: KOReader $version is unpacked (it starts when the page is opened)"
fi
echo "koreader: handed in: $(jq -r '"\(.handed.plugins | length) plugin(s), \(.handed.dictionaries) dictionary folder(s), \(.handed.fonts) font file(s) or folder(s)"' <<<"$body" 2>/dev/null || echo unknown)"
[[ $(jq -r '.handed.plugins | length' <<<"$body" 2>/dev/null || echo 0) != 0 ]] \
  || echo "koreader: note: no plugin was handed in yet (rooms/koreader/tools/handin.sh plugin <folder>.koplugin)"
unset answer body

# 4. One line per login, consumed by `bin/spielhaus secrets show` (names
# only; the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL koreader https://<host>:8444/koreader/ - KOREADER_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
