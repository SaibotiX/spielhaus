#!/usr/bin/env bash
# rooms/ai/wire.sh — runs after every `up`, once the AI room is healthy. The
# room's password and key come from .env at every start, so there is no user
# to create. Seven steps, in this order:
#   1. wait for /ai/ping through the service door (at most 120 s);
#   2. prove that the .env password logs in, and log that session out;
#   3. Claude Code: ask the room (never the host: its address would show) to
#      fetch the pinned package through the tunnel when it is not verified
#      yet, and wait for it (at most 180 x 10 s = 30 minutes; about 230 MB),
#      with a progress line `ai: note: ...` every minute. A failed fetch is
#      one WARN line and the script goes on (the page shows the failure and
#      has a button to try again);
#   4. the version check: the room runs `claude --version` and compares it
#      with AI_CLAUDE_VERSION: PASS or WARN;
#   5. the PDF helper, the same way, when its pin is set (about 25 MB);
#   6. the login state as a note (the user logs in once, in the Terminal
#      tab; the room cannot do that for them);
#   7. the login line for `bin/spielhaus secrets show` and the marker
#      data/ai/.wired.
# There is no `--rotate` branch: every value is read at every start
# (room.json rotate.env). Idempotent: a verified install is not fetched
# again. No secret is ever printed or put on a command line: the password
# reaches curl on stdin, the key and the session cookie through header files
# (-H @<(...)).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/ai"          # the service door: no identity header
marker="data/ai/.wired"
fail() { echo "FAIL ai $*" >&2; exit 1; }
# curl with the API key as a header file; never aborts
kcurl() { curl -H @<(printf 'Authorization: Bearer %s\n' "${AI_API_KEY:-}") "$@" || true; }
# status → the body of GET /ai/api/status, then a last line with the HTTP code
status() { kcurl -s -m 20 -w '\n%{http_code}' "$base/api/status"; }
# fetch <claude|pymupdf> → the HTTP code of the fetch request
fetch() {
  kcurl -s -o /dev/null -m 20 -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
    --data "{\"what\":\"$1\"}" "$base/api/fetch"
}

# 1. Wait until /ai/ping answers 200 through Caddy (max 120 s).
code=000
for _ in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/ping" || true)
  [[ $code == 200 ]] && break
  sleep 2
done
[[ $code == 200 ]] || fail "not reachable through Caddy after 120 s (HTTP $code)"

# 2. The .env password logs in: 303 and an ai_session cookie.
head=$(printf '%s' "${AI_PASSWORD:-}" |
       curl -s -m 20 -D - -o /dev/null --data-urlencode 'password@-' "$base/login" | tr -d '\r' || true)
code=$(head -n 1 <<<"$head" | awk '{print $2}')
cookie=$(grep -i '^set-cookie: *ai_session=' <<<"$head" | head -1 | sed -E 's/^[^:]*: *//; s/;.*//' || true)
[[ $code == 303 ]] || fail "login with the .env password answered HTTP ${code:-000} (want 303; README, Log in)"
[[ $cookie == ai_session=?* ]] || fail "login with the .env password set no ai_session cookie"
curl -s -o /dev/null -m 20 -X POST --data-binary '' -H 'Sec-Fetch-Site: same-origin' \
  -H @<(printf 'Cookie: %s\n' "$cookie") "$base/logout" || true
unset cookie head

# fetch_and_wait <what> <label> <turns of 10 s> → PASS line or WARN line;
# returns 0 when verified
fetch_and_wait() {
  local what=$1 label=$2 turns=$3 answer code body verified state turn=0 mb
  answer=$(status)
  code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
  [[ $code == 200 ]] || fail "GET /ai/api/status with AI_API_KEY answered HTTP ${code:-000} (want 200)"
  verified=$(jq -r ".$what.verified" <<<"$body" 2>/dev/null || true)
  if [[ $verified == true ]]; then
    echo "ai: $label is verified"
    return 0
  fi
  code=$(fetch "$what")
  if [[ $code != 202 ]]; then
    echo "WARN ai $label fetch failed: the room answered HTTP ${code:-000} to the fetch (want 202)"
    return 1
  fi
  while true; do
    sleep 10
    turn=$((turn + 1))
    answer=$(status)
    code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
    if [[ $code == 200 ]]; then
      verified=$(jq -r ".$what.verified" <<<"$body" 2>/dev/null || true)
      state=$(jq -r ".$what.fetch.state // \"\"" <<<"$body" 2>/dev/null || true)
      if [[ $verified == true ]]; then
        echo "ai: $label fetched and verified"
        return 0
      fi
      if [[ $state == failed ]]; then
        echo "WARN ai $label fetch failed: $(jq -r ".$what.fetch.error // \"no reason given\"" <<<"$body" 2>/dev/null || true)"
        return 1
      fi
      # idle while not verified: the room restarted mid-fetch; ask again
      [[ $state == idle ]] && fetch "$what" >/dev/null
      if ((turn % 6 == 0)); then
        mb=$(jq -r "\"\((.$what.fetch.bytes // 0) / 1000000 | floor) of \((.$what.fetch.total // 0) / 1000000 | floor)\"" <<<"$body" 2>/dev/null || true)
        echo "ai: note: fetching $label, ${mb:-0 of 0} MB"
      fi
    fi
    if ((turn >= turns)); then
      echo "WARN ai $label fetch failed: not verified after $((turns / 6)) minutes"
      return 1
    fi
  done
}

# 3. and 4. Claude Code, fetched and verified by the room, then its version.
if fetch_and_wait claude "Claude Code" 180; then
  answer=$(kcurl -s -m 60 -w '\n%{http_code}' "$base/api/claude/version")
  code=$(tail -n 1 <<<"$answer"); body=$(sed '$d' <<<"$answer")
  version=$(jq -r '.version // ""' <<<"$body" 2>/dev/null || true)
  if [[ $code == 200 ]] && jq -e '.matches == true' >/dev/null 2>&1 <<<"$body"; then
    echo "PASS ai claude code $version verified"
  else
    echo "WARN ai claude code answers version '${version:-none}' (HTTP $code), AI_CLAUDE_VERSION is ${AI_CLAUDE_VERSION:-unset}"
  fi
fi
unset answer body

# 5. The PDF helper, when it has a pin.
if [[ -n ${AI_PYMUPDF_URL:-} ]]; then
  fetch_and_wait pymupdf "the PDF helper" 30 || true
fi

# 6. The login state (only whether Claude Code's credentials file exists).
answer=$(status)
login=$(sed '$d' <<<"$answer" | jq -r '.login' 2>/dev/null || true)
if [[ $login == true ]]; then
  echo "ai: Claude Code is logged in"
else
  echo "ai: note: Claude Code is not logged in yet: open the Terminal tab and run claude"
fi
unset answer

# 7. One line per login, consumed by `bin/spielhaus secrets show` (names only;
# the room has a password and no user name, hence "-"), then the marker.
echo "CREDENTIAL ai https://<host>:8444/ai/ - AI_PASSWORD"
if [[ -L $marker ]]; then rm -f "$marker"; fi   # data/ is hostile: never touch through a symlink
touch "$marker"
