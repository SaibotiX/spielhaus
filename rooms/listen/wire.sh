#!/usr/bin/env bash
# rooms/listen/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent: on the first run creates Navidrome's first admin (LISTEN_USER,
# LISTEN_PASSWORD) through the service door, which carries no identity header,
# so no user can be created by the header first; on every run proves the
# .env password with /auth/login. Talks to nobody else.
# Never prints a secret: request bodies are built by jq from the environment
# and piped to curl, so no password appears on a command line.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/listen"
marker="data/listen/.wired"
# Written right after this script created the first admin, so a run that fails
# later does not mistake its own user for someone else's (books' pattern).
first_user="data/listen/.first-user"

# `wire.sh --rotate`: Navidrome documents no API for a password change, so
# the password is changed in the web UI first, then in .env (README, Good to
# know). The encryption key is never rotated.
if [[ "${1:-}" == "--rotate" ]]; then
  echo "listen: the password is changed in the web UI first, then in .env (rooms/listen/README.md, Good to know)" >&2
  exit 3
fi

# Caddy sets `Remote-User: spielhaus` on the main door; Navidrome would create
# a second user for any other name, so the .env user must be that name.
[[ ${LISTEN_USER:-} == spielhaus ]] || { echo "FAIL listen LISTEN_USER must be spielhaus (the name Caddy sends as Remote-User)" >&2; exit 1; }
[[ -n ${LISTEN_PASSWORD:-} ]] || { echo "FAIL listen LISTEN_PASSWORD is empty (run secrets init)" >&2; exit 1; }

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# The web app page is 200 once Navidrome is up; 000, Caddy's 5xx (room not up)
# and its fallback 404 (route not loaded) are not an answer.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/app/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL listen not reachable through Caddy after 120 s" >&2; exit 1; }

# The login body, from the exported environment (never on a command line).
body() { jq -cn '{username: env.LISTEN_USER, password: env.LISTEN_PASSWORD}'; }

# First admin: 200 creates it; 403 means a user already exists. Without the
# marker or the first-user stamp that is someone else's user (the marker
# rule); with the stamp the login proof below decides.
if [[ ! -e "$marker" && ! -e "$first_user" ]]; then
  code=$(body | curl -s -o /dev/null -w '%{http_code}' -m 20 -X POST "$base/auth/createAdmin" \
    -H 'Content-Type: application/json' --data-binary @- || true)
  case $code in
    200) touch "$first_user"; echo "listen: first admin created" ;;
    403) echo "FAIL listen someone else created the first user: wipe data/listen and re-run" >&2; exit 1 ;;
    *)   echo "FAIL listen createAdmin answered HTTP $code" >&2; exit 1 ;;
  esac
fi

# Prove the .env password (every run): /auth/login must accept it as an admin.
resp=$(body | curl -s -m 20 -X POST "$base/auth/login" -H 'Content-Type: application/json' --data-binary @- || true)
jq -e '(.token // "") != "" and .isAdmin == true' >/dev/null 2>&1 <<<"$resp" \
  || { echo "FAIL listen /auth/login refused the .env password for LISTEN_USER (or the user is not admin)" >&2; exit 1; }

# One line per login, consumed by `bin/spielhaus secrets show` (no values).
# The web UI needs no password (identity); client apps use this one.
echo "CREDENTIAL listen https://<host>/listen/ ${LISTEN_USER} LISTEN_PASSWORD"

# Reached only when everything above succeeded (set -e).
touch "$marker"
echo "listen: login proved"
