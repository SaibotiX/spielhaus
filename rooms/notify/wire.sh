#!/usr/bin/env bash
# rooms/notify/wire.sh — runs after every `up`, once ntfy is healthy.
# ntfy's users, grants and token come from server.yml (init.sh), so there is
# nothing to create here: this script proves that the token and the password
# from .env are accepted, sends ONE test message on the first start (to the
# topic `spielhaus`, which your notification app subscribes to), writes the .wired marker
# and prints the two login lines for `bin/spielhaus secrets show`.
# It talks to ntfy through its own door on the host loopback,
# http://127.0.0.1:8081/ (the notify door has no identity gate and is not
# imported into the service door). Idempotent; never
# prints a secret, and never puts one on a command line (curl reads the
# Authorization header from stdin with -K -).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8081"
marker="data/notify/.wired"

# `wire.sh --rotate`: notify has no password held inside the application
# (room.json rotate.password is empty). NOTIFY_PASSWORD and NOTIFY_TOKEN are
# rotated as values read at every start: new value into .env, then `up`
# re-renders server.yml. Nothing to apply here.
if [[ "${1:-}" == "--rotate" ]]; then
  exit 0
fi

# curl with credentials fed on stdin: nt token|password <curl arguments...>
nt() {
  local mode=$1; shift
  case $mode in
    token)    printf 'header = "Authorization: Bearer %s"\n' "$NOTIFY_TOKEN" | curl -K - "$@";;
    password) printf 'user = "%s:%s"\n' "$NOTIFY_USER" "$NOTIFY_PASSWORD" | curl -K - "$@";;
  esac
}

# Wait until ntfy answers through Caddy (max 120 s), then fail loudly.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL notify not reachable through Caddy after 120 s" >&2; exit 1; }

# The token and the password from .env are accepted (GET /v1/account names the user).
who=$(nt token -fsS -m 10 "$base/v1/account" 2>/dev/null | jq -r '.username // empty' 2>/dev/null || true)
[[ $who == "$NOTIFY_USER" ]] || { echo "FAIL notify the token from .env is not accepted by GET /v1/account (is auth-tokens loaded from server.yml?)" >&2; exit 1; }
who=$(nt password -fsS -m 10 "$base/v1/account" 2>/dev/null | jq -r '.username // empty' 2>/dev/null || true)
[[ $who == "$NOTIFY_USER" ]] || { echo "FAIL notify the password from .env is not accepted by GET /v1/account (is auth-users loaded from server.yml?)" >&2; exit 1; }

# One test message on the first start only (every later `up` would otherwise ring your devices).
if [[ ! -e $marker ]]; then
  code=$(nt token -s -o /dev/null -w '%{http_code}' -m 10 -H 'Title: Spielhaus' \
         --data-raw 'The notify room is set up. Messages from the house arrive here.' "$base/spielhaus" || true)
  [[ $code == 200 ]] || { echo "FAIL notify test message refused (HTTP $code)" >&2; exit 1; }
  echo "notify: test message sent"
fi

# One line per login, consumed by `bin/spielhaus secrets show` (names only).
echo "CREDENTIAL notify https://<host>:8443/ ${NOTIFY_USER} NOTIFY_PASSWORD"
echo "CREDENTIAL notify https://<host>:8443/ ${NOTIFY_USER} NOTIFY_TOKEN"

# Reached only when everything above succeeded (set -e).
touch "$marker"
