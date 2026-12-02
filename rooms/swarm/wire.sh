#!/usr/bin/env bash
# rooms/swarm/wire.sh — runs after every `up`, once the room is healthy.
# The room's password and key come from .env at every start, so there is no
# user to create. Four steps, in this order:
#   1. wait for /swarm/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. say what the room is doing, as notes: its generation, whether the
#      crawl runs or why it is held, how full the index is, and whether the
#      breaker is closed. A held crawl is not a failure of wiring: after
#      the very first start the house is measured without the crawl until
#      the operator starts it on the room's page (or SWARM_BASELINE_HOURS
#      have passed), and the page says so;
#   4. the login line for `bin/spielhaus secrets show` and the marker
#      data/swarm/.wired.
# There is no `--rotate` branch: both values are read at every start
# (room.json rotate.env). Idempotent. No secret is ever printed or put on a
# command line: the password reaches curl on stdin, the key and the session
# cookie through header files (-H @<(...)). The notes hold counts and
# states, never a torrent's name.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/swarm"       # the service door: no identity header
marker="data/swarm/.wired"
fail() { echo "FAIL swarm $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${SWARM_API_KEY:-}") "$@" || true; }

if [[ "${1:-}" == "--rotate" ]]; then
  echo "FAIL swarm has no password held in an application (rotate.env, not --rotate)" >&2
  exit 1
fi

# 1. Wait until /swarm/ping answers 200 through Caddy (max 120 s). 000,
# Caddy's 5xx (room not up) and its fallback 404 (route not loaded) do not count.
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and a swarm_session cookie.
head=$(printf '%s' "${SWARM_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
status=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *swarm_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $status == 303 ]] || fail "login with the .env password answered HTTP ${status:-000} (want 303)"
[[ $cookie == swarm_session=?* ]] || fail "login with the .env password set no swarm_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# 3. What the room is doing (through the key: states and counts only).
answer=$(kcurl -s -m 30 -w '\n%{http_code}' "$base/api/state")
code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
[[ $code == 200 ]] || fail "GET /swarm/api/state with SWARM_API_KEY answered HTTP ${code:-000} (want 200)"
jq -r '"swarm: generation \(.generation); the crawl: \(.valve[0]) (\(.valve[1])); the index holds about \(.latest.n_torrents // 0) torrent(s) in \(((.latest.db_bytes // 0) + (.latest.wal_bytes // 0)) / 1048576 | floor) MB of \(.cap_bytes / 1073741824 | floor) GB"' <<<"$body" 2>/dev/null \
  || echo "swarm: note: the room's state could not be read"
if [[ $(jq -r '.phase' <<<"$body" 2>/dev/null) == baseline ]]; then
  echo "swarm: note: the crawl is held until the operator starts it on the room's page (End the baseline, start the crawl)"
fi
[[ $(jq -r '.breaker.state' <<<"$body" 2>/dev/null) == closed ]] \
  || echo "WARN swarm the breaker is $(jq -r '.breaker.state' <<<"$body") ($(jq -r '.breaker.reason' <<<"$body")): the server was short of memory or disk; the room's page says more"
[[ $(jq -r '.schema_missing' <<<"$body" 2>/dev/null) == 0 ]] \
  || echo "WARN swarm this bitmagnet names $(jq -r '.schema_missing' <<<"$body") column(s) differently than the room reads them: no check is written"
[[ -n ${SWARM_TMDB_API_KEY:-} ]] || echo "swarm: note: no SWARM_TMDB_API_KEY: bitmagnet asks no film database (the room's README says how to add a key)"
unset answer body

# 4. One line per login, consumed by `bin/spielhaus secrets show` (names
# only; the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL swarm https://<host>:8444/swarm/ - SWARM_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
