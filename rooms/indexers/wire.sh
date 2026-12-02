#!/usr/bin/env bash
# rooms/indexers/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent: sets the Forms login (username/password) and telemetry off in
# the host config and keeps the search history at 7 days. Nothing else: the
# room ships with no indexer, no download client and no application. The
# operator adds the indexers and download clients they want in Prowlarr's own
# settings page (the butler's grabs need three clients by name: README, Good
# to know), and connects the stores to it there. Every call goes
# through the service door.
# Never prints a secret: the API key reaches curl as a header file and
# passwords reach jq by variable name through the environment, never a
# command line.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/indexers"
api="$base/api/v1"
marker="data/indexers/.wired"
key() { printf 'X-Api-Key: %s\n' "$INDEXERS_API_KEY"; }    # the key as a header file (-H @<(key)), never in argv
get() { curl -fsS -m 60 -H @<(key) "$api/$1"; }
send() { curl -fsS -m 90 -o /dev/null -w '%{http_code}' -X "$1" -H @<(key) -H 'Content-Type: application/json' "$api/$2" --data-binary @- ; }

# host config: login and telemetry; history cleanup 7 days
host_code=""
send_host() {                               # send_host <VAR>: PUT the host config with the password held in $VAR; the HTTP code lands in $host_code (000: no answer)
  local host body
  host=$(get config/host)
  body=$(jq --arg v "$1" '. + {authenticationMethod: "forms", authenticationRequired: "enabled", username: $ENV.INDEXERS_USER, password: $ENV[$v], passwordConfirmation: $ENV[$v], analyticsEnabled: false, historyCleanupDays: 7}' <<<"$host")
  host_code=$(printf '%s' "$body" | send PUT "config/host/$(jq -r '.id' <<<"$host")" || true)
}
put_host() {                                # put_host <VAR>
  send_host "$1"
  [[ $host_code =~ ^20[0-2]$ ]] || { echo "FAIL indexers PUT config/host" >&2; exit 1; }
}
# login_ok <VAR>: Prowlarr's Forms login accepts INDEXERS_USER with the password held in $VAR
# (a refused one redirects to ...loginFailed=true); the password travels on stdin.
login_ok() {
  local loc
  loc=$(printf '%s' "${!1}" | curl -s -o /dev/null -w '%{redirect_url}' -m 30 -X POST "$base/login" \
    --data-urlencode "username=${INDEXERS_USER}" --data-urlencode 'password@-' || true)
  [[ -n $loc && $loc != *loginFailed* ]]
}

# `wire.sh --rotate`: the new UI password from the environment (NEW_INDEXERS_PASSWORD).
# A 2xx answer means Prowlarr holds it: exit 0. Without one (refused, 5xx or a
# timeout) decide by the password Prowlarr now accepts (the room contract,
# --rotate); exit 1 only when the old one is certainly still in force.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_INDEXERS_PASSWORD:-} ]] || { echo "FAIL indexers NEW_INDEXERS_PASSWORD not set" >&2; exit 1; }
  send_host NEW_INDEXERS_PASSWORD
  if [[ $host_code =~ ^20[0-2]$ ]] || login_ok NEW_INDEXERS_PASSWORD; then
    echo "indexers: UI password changed"
    exit 0
  fi
  if login_ok INDEXERS_PASSWORD; then
    echo "FAIL indexers PUT config/host answered HTTP $host_code; the old password still works, nothing changed" >&2
  else
    echo "FAIL indexers PUT config/host answered HTTP $host_code and neither password logs in: run bin/spielhaus secrets rotate indexers again" >&2
  fi
  exit 1
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 -H @<(key) "$api/system/status" || true); [[ $code == 200 ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL indexers not reachable through Caddy after 120 s (or the API key is not the .env key)" >&2; exit 1; }

host=$(get config/host)
if [[ ! -e $marker || $(jq -r '[.authenticationMethod, .authenticationRequired, .username, .analyticsEnabled, (.historyCleanupDays // 0)] | join("|")' <<<"$host") != "forms|enabled|${INDEXERS_USER}|false|7" ]]; then
  put_host INDEXERS_PASSWORD
  echo "indexers: host config set (Forms login, telemetry off, history 7 days)"
fi

echo "CREDENTIAL indexers https://<host>/indexers/ ${INDEXERS_USER} INDEXERS_PASSWORD"
touch "$marker"
echo "indexers: $(get indexer | jq 'length') indexer(s) configured by the operator"
