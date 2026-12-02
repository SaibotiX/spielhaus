#!/usr/bin/env bash
# rooms/manga/wire.sh — runs after every `up` or `wake` that starts the room,
# once it is healthy. Idempotent. Through the service door (no identity
# header) it
#   - proves the .env login (AUTH_MODE=ui_login in rooms/manga/compose.yaml:
#     the GraphQL `login` mutation returns a bearer token),
#   - sets Suwayomi's extension store list, a field Spielhaus owns, on every
#     run through the GraphQL `setSettings` mutation, from the comma-separated
#     MANGA_EXTENSION_STORES (an empty variable gives an empty list: no store,
#     no third-party code). jq builds the list. On the pinned tag (v2.3.2243)
#     the GraphQL field is `extensionRepos` (its config key extensionStores
#     needs a restart, so the API does not expose it under that name); an
#     empty list leaves no store,
#   - prints the CREDENTIAL line and writes the .wired marker, after which
#     `up` publishes the route on the documents door.
# The room has no first-run endpoint: the login comes from .env at every
# start. Never prints a secret: the password reaches jq through the
# environment and curl through a config read from a file descriptor, never
# a command line.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/manga"
api="$base/api/graphql"
marker="data/manga/.wired"
die() { echo "FAIL manga $1" >&2; exit 1; }

# `wire.sh --rotate` is for passwords an application holds. This room has
# none: MANGA_PASSWORD is read at every start, so `secrets rotate manga`
# regenerates it in .env and runs `up manga` (room.json "rotate.env").
if [[ "${1:-}" == "--rotate" ]]; then
  echo "FAIL manga has no password held in the application (rotate.env, not --rotate)" >&2
  exit 1
fi

# gql <auth>: POST the GraphQL body from stdin; <auth> is a curl config line
# ("" = no credentials), read from a file descriptor, never argv. Prints the
# response body, a newline and the HTTP code (000 = no connection).
gql() {
  curl -s -m 60 -w '\n%{http_code}' -K <(printf '%s\n' "$1") \
    -X POST -H 'Content-Type: application/json' --data-binary @- "$api" 2>/dev/null || true
}
body() { printf '%s' "${1%$'\n'*}"; }
code() { printf '%s' "${1##*$'\n'}"; }

# login_auth <password variable>: the curl config line that authenticates
# MANGA_USER with that password, or nothing when the login is refused.
login_auth() {
  local res token
  # shellcheck disable=SC2016  # $u and $p are GraphQL variables, not shell ones
  res=$(jq -nc --arg v "$1" '{query: "mutation ($u: String!, $p: String!) { login(input: {username: $u, password: $p}) { accessToken } }",
                             variables: {u: env.MANGA_USER, p: $ENV[$v]}}' | gql "")
  token=$(body "$res" | jq -r '.data.login.accessToken // empty' 2>/dev/null || true)
  [[ -n $token ]] && printf 'header = "Authorization: Bearer %s"' "$token"
  return 0
}

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# The web UI under /manga/ answers 200; a redirect counts too. Caddy's 5xx
# and its fallback 404 do not.
answers() { c=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$base/" || true); [[ $c =~ ^[23][0-9][0-9]$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || die "not reachable through Caddy after 120 s"

grep -qE '^[[:space:]]*- AUTH_MODE=ui_login([[:space:]]|$)' rooms/manga/compose.yaml || die "AUTH_MODE in rooms/manga/compose.yaml is not ui_login"
auth=$(login_auth MANGA_PASSWORD)
[[ -n $auth ]] || die "the .env login is refused (run bin/spielhaus up manga so the container reads MANGA_USER and MANGA_PASSWORD)"

# The store-list field of the settings type (see the header).
field=extensionRepos

# The wanted list: MANGA_EXTENSION_STORES split at commas, blanks trimmed,
# empty entries dropped; [] when the variable is empty. Set on every run.
# shellcheck disable=SC2016  # $s is a GraphQL variable
res=$(jq -nc --arg f "$field" '
  ((env.MANGA_EXTENSION_STORES // "") | split(",") | map(gsub("^\\s+|\\s+$"; "")) | map(select(length > 0))) as $s
  | {query: "mutation ($s: [String!]!) { setSettings(input: {settings: {\($f): $s}}) { settings { \($f) } } }",
     variables: {s: $s}}' | gql "$auth")
[[ $(code "$res") == 200 ]] || die "setSettings ($field): HTTP $(code "$res")"
body "$res" | jq -e --arg f "$field" '
  ((env.MANGA_EXTENSION_STORES // "") | split(",") | map(gsub("^\\s+|\\s+$"; "")) | map(select(length > 0))) as $want
  | (.errors // [] | length) == 0 and .data.setSettings.settings[$f] == $want' >/dev/null 2>&1 \
  || die "setSettings ($field) did not store the list from MANGA_EXTENSION_STORES (a store URL Suwayomi refuses?)"
n=$(body "$res" | jq -r --arg f "$field" '.data.setSettings.settings[$f] | length' 2>/dev/null || echo '?')

echo "CREDENTIAL manga https://<host>:8444/manga/ ${MANGA_USER} MANGA_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
echo "manga: login works, extension stores set ($n)"
