#!/usr/bin/env bash
# rooms/vlc/wire.sh — runs after every `up`, once the room is healthy.
# The room's password and key come from .env at every start, so there is no
# user to create. Four steps, in this order:
#   1. wait for /vlc/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. say what the room has, as notes: which VLC was unpacked (or that none
#      was handed in yet), and how many files each shelf of the library
#      holds. A room without VLC is not a failure of wiring: it plays what
#      a browser plays by itself, and its page says what is missing;
#   4. the login line for `bin/spielhaus secrets show` and the marker
#      data/vlc/.wired.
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
base="http://127.0.0.1:8083/vlc"         # the service door: no identity header
marker="data/vlc/.wired"
fail() { echo "FAIL vlc $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${VLC_API_KEY:-}") "$@" || true; }

# 1. Wait until /vlc/ping answers 200 through Caddy (max 120 s). 000,
# Caddy's 5xx (room not up) and its fallback 404 (route not loaded) do not count.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and a vlc_session cookie.
head=$(printf '%s' "${VLC_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *vlc_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303)"
[[ $cookie == vlc_session=?* ]] || fail "login with the .env password set no vlc_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# 3. What the room has (through the key: states and counts only).
answer=$(kcurl -s -m 120 -w '\n%{http_code}' "$base/api/library")
code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
[[ $code == 200 ]] || fail "GET /vlc/api/library with VLC_API_KEY answered HTTP ${code:-000} (want 200)"
if [[ $(jq -r '.vlc.installed' <<<"$body" 2>/dev/null || echo false) == true ]]; then
  echo "vlc: VLC $(jq -r '.vlc.version' <<<"$body" 2>/dev/null || true) is unpacked (a run of it starts when a film needs it)"
else
  echo "vlc: note: VLC itself is not there yet: make its archive on your workstation (rooms/vlc/tools/bundle.sh), hand it in (rooms/vlc/tools/handin.sh <archive>), then bin/spielhaus up vlc. Until then the room plays only what a browser plays by itself."
fi
echo "vlc: the library holds $(jq -r '[.shelves[] | "\(.files) file(s) on the shelf \(.id)"] | join(", ")' <<<"$body" 2>/dev/null || echo an unknown number of files)"
unset answer body

# 4. One line per login, consumed by `bin/spielhaus secrets show` (names
# only; the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL vlc https://<host>:8444/vlc/ - VLC_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
