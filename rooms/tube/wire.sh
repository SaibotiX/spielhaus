#!/usr/bin/env bash
# rooms/tube/wire.sh — runs after every `up`, once the room is healthy.
# MeTube has no login, no API key and no connection to another room,
# so wiring is only: wait until the page answers
# through the service door, then write the .wired marker so `up` publishes
# the route on the documents door. Idempotent. Prints no secret (there is none).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/tube"
marker="data/tube/.wired"

# `wire.sh --rotate`: the room has nothing to rotate (room.json "rotate" is
# empty; bin/spielhaus refuses before calling this). Answer harmlessly.
if [[ "${1:-}" == "--rotate" ]]; then
  echo "tube: no login and no key, nothing to rotate"
  exit 0
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# MeTube's page is 200 once it is up; 000, Caddy's 5xx (room not up) and its
# fallback 404 (route not loaded) are not an answer.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL tube not reachable through Caddy after 120 s" >&2; exit 1; }

# No CREDENTIAL line: the room has no login.

# Reached only when everything above succeeded (set -e).
touch "$marker"
