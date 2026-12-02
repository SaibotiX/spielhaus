#!/usr/bin/env bash
# rooms/books/wire.sh — runs after every `up`, once the room is running.
# Idempotent. Through the service door (no identity header) it
#   - creates Bindery's first user once (POST /auth/setup with BOOKS_USER and
#     BOOKS_PASSWORD) and proves the .env login and the .env API key,
#   - keeps the auth mode at "enabled" (a login for every address, never
#     local-only: inside the tunnel every room counts as local) and the
#     telemetry setting off,
#   - upserts the root folder /library/books,
#   - sets once (create-once, a stamp): the import mode hardlink (v1),
#   - applies the optional metadata choices BOOKS_METADATA_PROVIDER and
#     BOOKS_METADATA_LANGUAGES from .env (empty: Bindery's own settings stay).
# It sets up no indexer and no download client: the operator adds those in
# Bindery's own settings page.
# `--rotate` applies NEW_BOOKS_PASSWORD (from the environment) and exits 0.
# Endpoints and field names follow the API of the pinned Bindery version
# (compose.yaml). Every refused call is a FAIL line with the HTTP code only
# (error bodies can echo submitted values).
# Secrets reach curl through a process substitution (-H @<(...)) or stdin,
# never argv; nothing secret is printed.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/books"
api="$base/api/v1"
marker="data/books/.wired"
# Written right after this script created the first user, so a run that fails
# later (a room down, say) does not mistake its own user for someone else's.
first_user="data/books/.first-user"
# The create-once settings are applied when their stamp is missing. A new
# group of settings gets the next number, so the next `up` applies it once
# and never re-applies the earlier groups (later changes in the UI survive).
stamp="data/books/.settings-v1"      # import mode hardlink
# The metadata choices last applied from .env (step 7), one file each.
provider_stamp="data/books/.metadata-provider"
languages_stamp="data/books/.metadata-languages"

# call <label> <curl args...>: the body on stdout on a 2xx; otherwise a FAIL
# line with the HTTP code only.
call() {
  local label=$1 res code; shift
  res=$(curl -sS -m 90 -w '\n%{http_code}' "$@" 2>/dev/null) || true
  code=${res##*$'\n'}
  if [[ $code =~ ^2[0-9][0-9]$ ]]; then printf '%s' "${res%$'\n'*}"; return 0; fi
  echo "FAIL books $label: HTTP ${code:-000}" >&2
  return 1
}
# rq <label> <path> <curl args...>: Bindery's API with the .env key.
rq() { local label=$1 path=$2; shift 2; call "$label" -H @<(printf 'X-Api-Key: %s\n' "$BOOKS_API_KEY") -H 'Content-Type: application/json' "$@" "$api$path"; }

# login_result <password variable>: ok | refused | rate-limited | HTTP <code>.
# The body is built by jq from the environment and sent on stdin.
login_result() {
  local code
  code=$(jq -cn --arg v "$1" '{username: env.BOOKS_USER, password: $ENV[$v], rememberMe: false}' \
    | curl -s -o /dev/null -m 20 -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data-binary @- "$api/auth/login" 2>/dev/null || true)
  case $code in
    200) echo ok ;;
    401) echo refused ;;
    429) echo rate-limited ;;
    *)   echo "HTTP ${code:-000}" ;;
  esac
}

# get_setting <key>: the stored value, or nothing when the key is unset (404).
get_setting() {
  local res code
  res=$(curl -sS -m 30 -w '\n%{http_code}' -H @<(printf 'X-Api-Key: %s\n' "$BOOKS_API_KEY") "$api/setting/$1" 2>/dev/null) || true
  code=${res##*$'\n'}
  case $code in
    200) jq -r '.value // empty' <<<"${res%$'\n'*}" ;;
    404) ;;
    *)   echo "FAIL books setting $1: HTTP ${code:-000}" >&2; return 1 ;;
  esac
}
# put_setting <key> <value>
put_setting() { jq -cn --arg v "$2" '{value: $v}' | rq "setting $1" "/setting/$1" -X PUT --data-binary @- >/dev/null; }

# `wire.sh --rotate`: Bindery changes a password with POST /auth/password
# ({currentPassword, newPassword}); the API key acts as the admin, and
# .env still holds the current password at this point.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_BOOKS_PASSWORD:-} ]] || { echo "FAIL books NEW_BOOKS_PASSWORD not set" >&2; exit 1; }
  (( ${#NEW_BOOKS_PASSWORD} >= 8 )) || { echo "FAIL books NEW_BOOKS_PASSWORD is shorter than 8 characters" >&2; exit 1; }
  if jq -cn '{currentPassword: env.BOOKS_PASSWORD, newPassword: env.NEW_BOOKS_PASSWORD}' \
      | rq "auth/password" /auth/password -X POST --data-binary @- >/dev/null; then
    echo "books: login password changed"
    # Bindery already holds the new password, so exit 0 even if this check
    # fails (`secrets check` runs next and reports it).
    [[ $(login_result NEW_BOOKS_PASSWORD) == ok ]] || echo "WARN books the new password is set but the login check did not confirm it; bin/spielhaus secrets check reports it" >&2
    exit 0
  fi
  # No 2xx (refused, 5xx or a timeout): decide by the password Bindery now
  # accepts (the room contract, --rotate); exit 1 only when the old one
  # is certainly still in force.
  if [[ $(login_result NEW_BOOKS_PASSWORD) == ok ]]; then
    echo "books: login password changed"
    exit 0
  fi
  if [[ $(login_result BOOKS_PASSWORD) == ok ]]; then
    echo "FAIL books password change failed; the old password still works, nothing changed" >&2
  else
    echo "FAIL books password change failed and neither password logs in" >&2
  fi
  exit 1
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# Bindery's web page under /books/ is 200 once it is up.
answers() { code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL books not reachable through Caddy after 120 s" >&2; exit 1; }

# 1. First user (the marker rule). /auth/status is public and says
#    whether a user exists; /auth/setup answers 409 once one does.
status=$(call "auth/status" "$api/auth/status")
if jq -e '.setupRequired == true' <<<"$status" >/dev/null; then
  code=$(jq -cn '{username: env.BOOKS_USER, password: env.BOOKS_PASSWORD}' \
    | curl -s -o /dev/null -m 30 -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data-binary @- "$api/auth/setup" || true)
  case $code in
    200) touch "$first_user"; echo "books: first user created" ;;
    409) echo "FAIL books someone else created the first user: wipe data/books and re-run" >&2; exit 1 ;;
    *)   echo "FAIL books auth/setup answered HTTP $code" >&2; exit 1 ;;
  esac
elif [[ ! -e $marker && ! -e $first_user ]]; then
  echo "FAIL books someone else created the first user: wipe data/books and re-run" >&2
  exit 1
fi

# 2. The .env login must work (and the user must be an admin, checked below).
r=$(login_result BOOKS_PASSWORD)
[[ $r == ok ]] || { echo "FAIL books the .env login for BOOKS_USER does not work ($r)" >&2; exit 1; }

# 3. The .env key must be the one Bindery holds. Bindery reads BINDERY_API_KEY
#    only on its very first start; a different key in .env is refused here.
code=$(curl -s -o /dev/null -m 20 -w '%{http_code}' -H @<(printf 'X-Api-Key: %s\n' "$BOOKS_API_KEY") "$api/system/status" || true)
[[ $code == 200 ]] || { echo "FAIL books BOOKS_API_KEY is refused (HTTP $code): Bindery takes the .env key only on its first start" >&2; exit 1; }
rq "auth/users" /auth/users | jq -e 'any(.[]; .username == env.BOOKS_USER and .role == "admin")' >/dev/null \
  || { echo "FAIL books BOOKS_USER is not an admin in Bindery" >&2; exit 1; }

# 4. Owned security settings, re-applied whenever they differ: a login for
#    every address and no telemetry ping.
mode=$(rq "auth/config" /auth/config | jq -r '.mode // empty')
if [[ $mode == enabled ]]; then
  echo "books: auth mode enabled"
else
  jq -cn '{mode: "enabled"}' | rq "auth/mode" /auth/mode -X PUT --data-binary @- >/dev/null
  echo "books: auth mode set to enabled"
fi
if [[ $(get_setting telemetry.enabled) == false ]]; then
  echo "books: telemetry off"
else
  put_setting telemetry.enabled false
  echo "books: telemetry switched off"
fi

# 5. Root folder, matched by path.
if rq "rootfolder" /rootfolder | jq -e 'any(.[]; .path == "/library/books")' >/dev/null; then
  echo "books: root folder present"
else
  jq -cn '{path: "/library/books"}' | rq "rootfolder create" /rootfolder -X POST --data-binary @- >/dev/null
  echo "books: root folder created"
fi

# 6. Create-once settings (a later change in the UI survives): hardlink
#    imports, so a finished download costs no extra disk space.
if [[ -e $stamp ]]; then
  echo "books: create-once settings already applied ($(basename "$stamp"))"
else
  put_setting import.mode hardlink
  touch "$stamp"
  echo "books: import mode hardlink applied"
fi

# 7. Metadata, optional, from .env:
#    BOOKS_METADATA_PROVIDER   a provider id as Bindery's metadata settings
#                              name it; it becomes the primary metadata source
#                              (the other sources keep enriching).
#    BOOKS_METADATA_LANGUAGES  Bindery's comma-separated language codes (for
#                              example eng,fre); every metadata profile that
#                              does not already allow all of them gets exactly
#                              this list (an empty or "any" list already allows
#                              every language and is left alone).
#    Empty or unset: Bindery's own setting is not touched. Each value is
#    applied once and recorded in its stamp, so a later change in the UI
#    survives until the .env value itself changes.
# last_applied <stamp>: the value recorded by the last run, or nothing.
last_applied() { if [[ -f $1 && ! -L $1 ]]; then head -n 1 -- "$1" || true; fi; }
# record <stamp> <value>: never written through a symlink (data/ is hostile).
record() { rm -f -- "$1"; printf '%s\n' "$2" > "$1"; }

provider=${BOOKS_METADATA_PROVIDER:-}
if [[ -z $provider ]]; then
  echo "books: metadata provider left to Bindery (BOOKS_METADATA_PROVIDER empty)"
elif [[ ! $provider =~ ^[A-Za-z0-9_.-]+$ ]]; then
  echo "FAIL books BOOKS_METADATA_PROVIDER may hold only letters, digits, '.', '_' and '-'" >&2; exit 1
elif [[ $(last_applied "$provider_stamp") == "$provider" ]]; then
  echo "books: metadata provider already applied"
else
  put_setting metadata.primary_provider "$provider"
  record "$provider_stamp" "$provider"
  echo "books: metadata provider set to $provider"
fi

languages=$(tr -d '[:space:]' <<<"${BOOKS_METADATA_LANGUAGES:-}" | tr '[:upper:]' '[:lower:]')
if [[ -z $languages ]]; then
  echo "books: metadata languages left to Bindery (BOOKS_METADATA_LANGUAGES empty)"
elif [[ ! $languages =~ ^[a-z]+(,[a-z]+)*$ ]]; then
  echo "FAIL books BOOKS_METADATA_LANGUAGES must be comma-separated language codes, for example eng,fre" >&2; exit 1
elif [[ $(last_applied "$languages_stamp") == "$languages" ]]; then
  echo "books: metadata languages already applied"
else
  profiles=$(rq "metadataprofile list" /metadataprofile)
  jq -e 'type == "array"' <<<"$profiles" >/dev/null || { echo "FAIL books metadataprofile list is not a list" >&2; exit 1; }
  n=0
  while IFS= read -r prof; do
    [[ -n $prof ]] || continue
    if jq -e --arg want "$languages" '(.allowedLanguages // "" | ascii_downcase | gsub("\\s"; "")) as $l
        | $l == "" or $l == "any" or (($want | split(",")) - ($l | split(",")) == [])' <<<"$prof" >/dev/null; then continue; fi
    jq -c --arg want "$languages" '.allowedLanguages = $want | del(.createdAt)' <<<"$prof" \
      | rq "metadataprofile update" "/metadataprofile/$(jq -r '.id' <<<"$prof")" -X PUT --data-binary @- >/dev/null
    n=$((n + 1))
  done < <(jq -c '.[]' <<<"$profiles")
  record "$languages_stamp" "$languages"
  echo "books: metadata languages $languages set in $n profile(s)"
fi

# One line per login, consumed by `bin/spielhaus secrets show` (no values).
echo "CREDENTIAL books https://<host>/books/ ${BOOKS_USER} BOOKS_PASSWORD"

# Reached only when everything above succeeded (set -e).
touch "$marker"
echo "books: wired"
