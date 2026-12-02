#!/usr/bin/env bash
# rooms/hub2/wire.sh — runs after every `up`, once the hub is healthy.
# The hub's password and API key come from .env at every start, so there is
# no user to create. This script waits for the hub through the service door,
# proves that the .env password logs in (and logs that session out again),
# prints the login line (no secret in it) and writes the .wired
# marker. There is no `--rotate` branch: both values are read at every
# start (room.json rotate.env). Idempotent. No secret is ever printed or put
# on a command line: the password reaches curl on stdin, the session cookie
# through a header file (-H @<(...)).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/hub"          # the service door: no identity header
marker="data/hub2/.wired"
fail() { echo "FAIL hub2 $*" >&2; exit 1; }

# Wait until /hub/ping answers 200 through Caddy (max 120 s). 000, Caddy's
# 5xx (room not up) and its fallback 404 (route not loaded) do not count; a
# 503 from the hub means its scheduler stalled and is a FAIL after the wait.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
if [[ $code == 503 ]]; then
  fail "/hub/ping answers 503 after 120 s: the hub's scheduler stalled (see bin/spielhaus logs hub2)"
elif [[ $code != 200 ]]; then
  fail "not reachable through Caddy after 120 s (HTTP $code)"
fi

# The .env password logs in: 303 and a hub_session cookie.
head=$(printf '%s' "$HUB2_PASSWORD" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *hub_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303; check HUB2_PASSWORD in .env)"
[[ $cookie == hub_session=?* ]] || fail "login with the .env password set no hub_session cookie"
# Log that session out again, so wiring leaves no session behind.
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# One line per login, consumed by `bin/spielhaus secrets show` (names only;
# the hub has a password and no user name, hence "-").
echo "CREDENTIAL hub2 https://<host>:8444/hub/ - HUB2_PASSWORD"

# Reached only when everything above succeeded (set -e).
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
