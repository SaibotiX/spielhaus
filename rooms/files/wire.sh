#!/usr/bin/env bash
# rooms/files/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent. copyparty has no first-run endpoint: its one account comes from
# the configuration init.sh renders, so this script only proves, through the
# service door, that the room answers and that the .env login works, prints
# the login line for `secrets show` and writes the .wired marker. It talks to
# no other room. Never prints a secret: the password reaches curl on stdin as
# a config line, never on the command line.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/files"
marker="data/files/.wired"

# `wire.sh --rotate`: nothing to apply in the application. FILES_PASSWORD is
# read at every start (room.json "rotate.env"): the new value in .env,
# rendered by init.sh on the following `up`, is the whole rotation.
if [[ "${1:-}" == "--rotate" ]]; then
  echo "files: the password is applied from .env by init.sh on the next up"
  exit 0
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# copyparty answers its root with 200 (the control panel) for everyone.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL files not reachable through Caddy after 120 s" >&2; exit 1; }

# The .env login works: the volume listing names the account as the caller.
acct=$(printf 'user = "%s:%s"\n' "$FILES_USER" "$FILES_PASSWORD" \
  | curl -sS -m 20 -K - "$base/?ls" | jq -r '.acct // empty' 2>/dev/null || true)
[[ $acct == "$FILES_USER" ]] || { echo "FAIL files the .env login is refused (is data/files/copyparty.conf rendered?)" >&2; exit 1; }

echo "CREDENTIAL files https://<host>:8444/files/ ${FILES_USER} FILES_PASSWORD"
touch "$marker"
echo "files: login proven"
