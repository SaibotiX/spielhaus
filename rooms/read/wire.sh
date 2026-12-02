#!/usr/bin/env bash
# rooms/read/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent, through the service door (no identity header): on the first
# run registers Kavita's first user (READ_USER, READ_PASSWORD), who becomes
# the admin; on every run logs in with the .env password, keeps
# allowStatCollection=false, baseUrl /read/ and enableFolderWatching=true in
# /api/Settings (fields Spielhaus owns; set first and
# read back), then
# creates the libraries Books (/library/books) and Manga
# (/library/manga/mangas) if they are missing (create-once). Talks to no
# other room. `--rotate` changes the password. A refused
# call prints Kavita's error text (never a secret). Never prints a secret:
# request bodies are built by jq from the environment and piped to curl,
# the login token reaches curl through a file descriptor.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/read"
marker="data/read/.wired"
# Written right after this script created the first user, so a run that fails
# later does not mistake its own user for someone else's (books' pattern).
first_user="data/read/.first-user"
token=""

[[ -n ${READ_USER:-} && -n ${READ_PASSWORD:-} ]] || { echo "FAIL read READ_USER or READ_PASSWORD is empty (run secrets init)" >&2; exit 1; }

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# Kavita's page is 200 once it is up; 000, Caddy's 5xx (room not up) and its
# fallback 404 (route not loaded) are not an answer.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL read not reachable through Caddy after 120 s" >&2; exit 1; }

# login <VARIABLE>: logs READ_USER in with the password held in that
# environment variable and prints Kavita's token (empty when refused). Only
# the variable's name is on the command line.
login() {
  jq -cn --arg v "$1" '{username: env.READ_USER, password: env[$v]}' \
    | curl -s -m 30 -X POST "$base/api/Account/login" -H 'Content-Type: application/json' --data-binary @- \
    | jq -r '.token // empty' 2>/dev/null || true
}
# api <method> <path> [curl args...]: an authenticated call with $token.
api() {
  local m=$1 p=$2; shift 2
  curl -fsS -m 60 -X "$m" -H @<(printf 'Authorization: Bearer %s\n' "$token") "$@" "$base$p"
}
# call <method> <path> [curl args...]: like api, but prints the body on
# success and, on any other answer, a FAIL line with the HTTP code and the
# first 600 characters of Kavita's error text (JSON with field names and
# messages; the bodies sent through call carry no password or token).
call() {
  local m=$1 p=$2 out code; shift 2
  out=$(curl -sS -m 60 -w '\n%{http_code}' -X "$m" -H @<(printf 'Authorization: Bearer %s\n' "$token") "$@" "$base$p") \
    || { echo "FAIL read $m ${p%%\?*}: no answer" >&2; return 1; }
  code=$(tail -n1 <<<"$out"); out=$(sed '$d' <<<"$out")
  if [[ $code != 2?? ]]; then
    printf 'FAIL read %s %s answered HTTP %s: %s\n' "$m" "${p%%\?*}" "$code" "$(tr -s '\r\n\t' ' ' <<<"$out" | cut -c1-600)" >&2
    return 1
  fi
  printf '%s\n' "$out"
}

# `wire.sh --rotate`: bin/spielhaus hands the new password over as
# NEW_READ_PASSWORD in the environment; READ_PASSWORD is still the old one.
# Kavita changes it with POST /api/Account/reset-password (userName, the new
# password, the old one), then checks that the new one logs in. Exit 0 =
# applied (Kavita accepted the call), any other exit leaves .env untouched.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_READ_PASSWORD:-} ]] || { echo "FAIL read NEW_READ_PASSWORD is not in the environment" >&2; exit 1; }
  token=$(login READ_PASSWORD)
  [[ -n $token ]] || { echo "FAIL read the old READ_PASSWORD was refused; nothing changed" >&2; exit 1; }
  if ! jq -cn '{userName: env.READ_USER, password: env.NEW_READ_PASSWORD, oldPassword: env.READ_PASSWORD}' \
      | api POST /api/Account/reset-password -H 'Content-Type: application/json' --data-binary @- >/dev/null; then
    # No 2xx (refused, 5xx or a timeout): decide by the password Kavita now
    # accepts (the room contract, --rotate); exit 1 only when the old one
    # is certainly still in force.
    if [[ -n $(login NEW_READ_PASSWORD) ]]; then
      echo "read: password changed in Kavita"
      exit 0
    fi
    if [[ -n $(login READ_PASSWORD) ]]; then
      echo "FAIL read reset-password failed; the old password still works, nothing changed" >&2
    else
      echo "FAIL read reset-password failed and neither password logs in" >&2
    fi
    exit 1
  fi
  # Kavita has accepted the new password: exit 0 from here on, or .env would
  # keep the old value and the new one would be lost. A refused login is only
  # reported; the `secrets check` that follows the rotation fails on it.
  if [[ -z $(login NEW_READ_PASSWORD) ]]; then
    echo "WARN read Kavita accepted the new password but refused it at the login check; see bin/spielhaus secrets check" >&2
  fi
  echo "read: password changed in Kavita"
  exit 0
fi

# First user: Kavita's register works only while no user exists (the first
# one becomes the admin); afterwards it answers 400. Without the marker or
# the first-user stamp a 400 is someone else's user (the marker rule); with
# the stamp the login proof below decides.
if [[ ! -e "$marker" && ! -e "$first_user" ]]; then
  code=$(jq -cn '{username: env.READ_USER, email: (env.READ_USER + "@example.org"), password: env.READ_PASSWORD}' \
    | curl -s -o /dev/null -w '%{http_code}' -m 60 -X POST "$base/api/Account/register" \
        -H 'Content-Type: application/json' --data-binary @- || true)
  case $code in
    200) touch "$first_user"; echo "read: first user created" ;;
    400) echo "FAIL read someone else created the first user: wipe data/read and re-run" >&2; exit 1 ;;
    *)   echo "FAIL read register answered HTTP $code" >&2; exit 1 ;;
  esac
fi

# Prove the .env password (every run) and keep the token for the calls below.
token=$(login READ_PASSWORD)
[[ -n $token ]] || { echo "FAIL read Kavita refused the .env password for READ_USER" >&2; exit 1; }

# Owned settings first, before anything else can
# fail: allowStatCollection false (the telemetry switch), baseUrl /read/
# (the prefix Caddy passes through; Kavita also copies it from
# appsettings.json into its settings at every start, so posting the settings
# back never resets it to "/") and enableFolderWatching true (the server-wide
# switch without which the libraries' folderWatching does nothing, so files
# deleted elsewhere leave the room without waiting for the daily scan). GET
# the settings, change only these three fields, POST the full body back only
# if something differs, then GET again and prove all three values.
settings=$(call GET /api/Settings) || exit 1
jq -e 'type == "object" and has("allowStatCollection") and has("baseUrl") and has("enableFolderWatching")' >/dev/null 2>&1 <<<"$settings" \
  || { echo "FAIL read GET /api/Settings has no allowStatCollection, baseUrl or enableFolderWatching field (confirm the names for this version)" >&2; exit 1; }
want=$(jq -c '.allowStatCollection = false | .baseUrl = "/read/" | .enableFolderWatching = true' <<<"$settings")
if [[ $(jq -cS . <<<"$settings") != "$(jq -cS . <<<"$want")" ]]; then
  call POST /api/Settings -H 'Content-Type: application/json' --data-binary @- >/dev/null <<<"$want" || exit 1
  echo "read: owned settings applied (allowStatCollection false, baseUrl /read/, enableFolderWatching true)"
fi
now=$(call GET /api/Settings | jq -r '"\(.allowStatCollection) \(.baseUrl) \(.enableFolderWatching)"' 2>/dev/null || true)
[[ $now == "false /read/ true" ]] \
  || { echo "FAIL read the owned settings did not stick: allowStatCollection baseUrl enableFolderWatching is '${now:-no answer}' (want 'false /read/ true')" >&2; exit 1; }

# Libraries (create-once): Books and Manga. A library counts as present when
# one has the name or already holds the folder, so a library renamed in the UI
# is left alone and never duplicated. Types: 2 Book, 0 Manga; file groups
# 1 archive, 2 EPUB, 3 PDF, 4 images (the UI's default); folder watching on,
# so new and deleted files show up without waiting for the scheduled scan.
# Kavita 0.9.1 refuses a body without a valid metadataProvider (the enum has
# no 0; each library type allows its own set), so the first one Kavita lists
# for the type is sent. It only matters for online metadata, which needs the internet
# this room does not have; metadata matching and scrobbling stay off.
libs=$(call GET /api/Library/libraries) || exit 1
create_library() {                         # create_library <name> <type> <folder>
  local mp
  if jq -e --arg n "$1" --arg f "$3" 'any(.[]; .name == $n or ((.folders // []) | index($f) != null))' >/dev/null 2>&1 <<<"$libs"; then return 0; fi
  mp=$(call GET "/api/Library/metadata-providers?libraryType=$2" | jq -c 'if type == "array" and length > 0 then .[0] else null end' 2>/dev/null) \
    || { echo "FAIL read the metadata providers for library type $2 could not be read" >&2; exit 1; }
  jq -cn --arg n "$1" --argjson t "$2" --arg f "$3" --argjson mp "${mp:-null}" '{id: 0, name: $n, type: $t, folders: [$f],
      folderWatching: true, includeInDashboard: true, includeInSearch: true,
      manageCollections: true, manageReadingLists: true, allowScrobbling: false,
      allowMetadataMatching: false, enableMetadata: true,
      removePrefixForSortName: false, inheritWebLinksFromFirstChapter: false,
      defaultLanguage: "", metadataProvider: $mp,
      fileGroupTypes: [1, 2, 3, 4], excludePatterns: []}
      | if .metadataProvider == null then del(.metadataProvider) else . end' \
    | call POST /api/Library/create -H 'Content-Type: application/json' --data-binary @- >/dev/null \
    || { echo "FAIL read creating the library $1 failed" >&2; exit 1; }
  echo "read: library $1 created"
}
create_library Books 2 /library/books
create_library Manga 0 /library/manga/mangas

# One line per login, consumed by `bin/spielhaus secrets show` (no values).
echo "CREDENTIAL read https://<host>:8444/read/ ${READ_USER} READ_PASSWORD"

# Reached only when everything above succeeded (set -e).
touch "$marker"
echo "read: wired"
