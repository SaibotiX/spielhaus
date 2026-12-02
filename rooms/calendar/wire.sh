#!/usr/bin/env bash
# rooms/calendar/wire.sh — runs after every `up`, once Radicale is healthy.
# Radicale's login comes from the users file init.sh renders, so there is
# nothing to create here: this script waits for the room through the service
# door, proves that the .env login is accepted (a PROPFIND on the user's
# principal answers 207; Radicale creates the principal collection on the
# first authenticated request), prints the login line for
# `bin/spielhaus secrets show` and writes the .wired marker. The calendars
# and lists are made in a CalDAV client. There is no `--rotate` branch: the
# password is applied at every start by the rendered users file (room.json
# rotate.env). Idempotent; never prints a secret, and never puts one on a
# command line (curl reads the login from stdin with -K -).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/calendar"     # the service door: no identity header
marker="data/calendar/.wired"

# Wait until Radicale answers through Caddy (max 120 s), then fail loudly.
# A 2xx, a 3xx or Radicale's own 401 counts as an answer; 000, Caddy's 5xx
# (room not up) and its fallback 404 (route not loaded) do not.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL calendar not reachable through Caddy after 120 s" >&2; exit 1; }

# The .env login is accepted: PROPFIND on the principal answers 207.
code=$(printf 'user = "%s:%s"\n' "$CALENDAR_USER" "$CALENDAR_PASSWORD" |
       curl -K - -s -o /dev/null -w '%{http_code}' -m 20 -X PROPFIND -H 'Depth: 0' \
         "$base/${CALENDAR_USER}/" || true)
[[ $code == 207 ]] || { echo "FAIL calendar PROPFIND on the principal with the .env login answered HTTP $code (want 207)" >&2; exit 1; }

# One line per login, consumed by `bin/spielhaus secrets show` (names only).
echo "CREDENTIAL calendar https://<host>/calendar/ ${CALENDAR_USER} CALENDAR_PASSWORD"

# Reached only when everything above succeeded (set -e).
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
