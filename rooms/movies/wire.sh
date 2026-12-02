#!/usr/bin/env bash
# rooms/movies/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent. Through the service door (no identity header) it
#   - sets Radarr's login (user and password from .env, PUT /config/host),
#   - upserts the root folder /library/movies,
#   - applies the create-once settings once (media management, naming,
#     completed-download handling, quality sizes and profile); a later
#     change in the UI survives.
# It sets up no indexer and no download client: the operator adds those in
# Radarr's own settings page.
# `--rotate` applies NEW_MOVIES_PASSWORD (from the environment) and exits 0.
# Secrets reach curl and jq through the environment, stdin or a header file
# (-H @<(...)), never argv; nothing is printed.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/movies"
api="$base/api/v3"
marker="data/movies/.wired"
# The create-once settings are applied when this stamp is missing. Bump the
# number when the settings below change, so the next `up` applies them once.
stamp="data/movies/.settings-v1"

# call <label> <curl args...>: the body on stdout on a 2xx; otherwise a FAIL
# line with the HTTP code only (error bodies can echo submitted values).
call() {
  local label=$1 res code; shift
  res=$(curl -sS -m 90 -w '\n%{http_code}' "$@" 2>/dev/null) || true
  code=${res##*$'\n'}
  if [[ $code =~ ^2[0-9][0-9]$ ]]; then printf '%s' "${res%$'\n'*}"; return 0; fi
  echo "FAIL movies $label: HTTP ${code:-000}" >&2
  return 1
}
hdr_key() { printf 'X-Api-Key: %s\n' "${!1}"; }               # hdr_key <VAR>: the key as a header file for curl (-H @<(hdr_key VAR))
rq() { local label=$1 path=$2; shift 2; call "$label" -H @<(hdr_key MOVIES_API_KEY) -H 'Content-Type: application/json' "$@" "$api$path"; }

# login_result <user> <password>: ok | refused | HTTP <code>. Radarr's Forms
# login answers a redirect: to the app with a cookie, or to login?loginFailed.
login_result() {
  local hdr code loc
  hdr=$(printf '%s' "$2" | jq -Rsj --arg u "$1" '"username=\($u|@uri)&password=\(.|@uri)&rememberMe=on"' \
    | curl -s -m 20 -o /dev/null -D - -X POST -H 'Content-Type: application/x-www-form-urlencoded' --data-binary @- "$base/login" 2>/dev/null | tr -d '\r' || true)
  code=$(awk 'NR==1 {print $2}' <<<"$hdr")
  loc=$(grep -i '^location:' <<<"$hdr" | head -1 || true)
  if [[ $code =~ ^30[1237]$ && $loc != *loginFailed* ]] && grep -qi '^set-cookie:' <<<"$hdr"; then echo ok
  elif [[ $loc == *loginFailed* || $code == 401 ]]; then echo refused
  else echo "HTTP ${code:-000}"; fi
}

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# Radarr's root answers 302 to /movies/login.
answers() { code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL movies not reachable through Caddy after 120 s" >&2; exit 1; }

# set_login <password variable>: PUT /config/host with the .env user and the
# password read from the environment (jq's $ENV, never argv).
set_login() {
  local pwvar=$1 host id
  host=$(rq "config/host" /config/host)
  id=$(jq -r '.id' <<<"$host")
  jq -c --arg u "$MOVIES_USER" --arg v "$pwvar" \
    '.username = $u | .password = $ENV[$v] | .passwordConfirmation = $ENV[$v]
     | .authenticationMethod = "forms" | .authenticationRequired = "enabled"' <<<"$host" \
    | rq "config/host update" "/config/host/$id" -X PUT --data-binary @- >/dev/null
}

# use_running_key: `secrets rotate movies` calls `--rotate` first, while .env
# still holds the MOVIES_API_KEY the running Radarr accepts; only afterwards
# does it write a new key and restart the room (it reads the key at start).
# If the .env key is refused all the same (an earlier rotation wrote .env but
# its `up` failed), take the running key from initialize.json after a Forms
# login with the .env password, which is still the current one at that
# moment. The cookie jar is a private temporary file, removed on exit;
# nothing is printed.
jar=""
trap '[[ -z $jar ]] || rm -f "$jar"' EXIT
use_running_key() {
  local code key
  code=$(curl -s -o /dev/null -m 20 -w '%{http_code}' -H @<(hdr_key MOVIES_API_KEY) "$api/system/status" || true)
  [[ $code == 401 ]] || return 0
  jar=$(mktemp)
  printf '%s' "$MOVIES_PASSWORD" | jq -Rsj --arg u "$MOVIES_USER" '"username=\($u|@uri)&password=\(.|@uri)"' \
    | curl -s -m 20 -o /dev/null -c "$jar" -X POST -H 'Content-Type: application/x-www-form-urlencoded' --data-binary @- "$base/login" 2>/dev/null || true
  key=$(curl -s -m 20 -b "$jar" "$base/initialize.json" 2>/dev/null \
    | grep -o -E "apiKey\"?[[:space:]]*:[[:space:]]*[\"']?[A-Za-z0-9]+" | grep -o -E '[A-Za-z0-9]+$' | head -1 || true)
  rm -f "$jar"; jar=""
  [[ -n $key ]] || { echo "FAIL movies the .env API key is refused and the running key could not be read (login with the .env password failed?)" >&2; exit 1; }
  # shellcheck disable=SC2034  # read by name: hdr_key's ${!1} and jq's $ENV
  MOVIES_API_KEY=$key
}

# `wire.sh --rotate`: the new UI password arrives as NEW_MOVIES_PASSWORD.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_MOVIES_PASSWORD:-} ]] || { echo "FAIL movies NEW_MOVIES_PASSWORD not set" >&2; exit 1; }
  use_running_key
  set_login NEW_MOVIES_PASSWORD
  echo "movies: login password changed"
  # The app already holds the new password, so exit 0 even if this check fails
  # (`secrets check` runs next and reports it).
  [[ $(login_result "$MOVIES_USER" "$NEW_MOVIES_PASSWORD") == ok ]] || echo "movies: note: the new password was set but the login check did not confirm it" >&2
  exit 0
fi

# Every other run needs the .env key to be the one Radarr runs with.
rq "system/status" /system/status >/dev/null

# 1. Login: Forms + Enabled come from the environment;
#    the user and password are applied only when the .env login does not work.
if [[ $(login_result "$MOVIES_USER" "$MOVIES_PASSWORD") == ok ]]; then
  echo "movies: login up to date"
else
  set_login MOVIES_PASSWORD
  r=$(login_result "$MOVIES_USER" "$MOVIES_PASSWORD")
  [[ $r == ok ]] || { echo "FAIL movies the .env login does not work after PUT /config/host ($r)" >&2; exit 1; }
  echo "movies: login set"
fi
[[ $(login_result "$MOVIES_USER" "not-the-password") != ok ]] || { echo "FAIL movies a wrong password is accepted" >&2; exit 1; }

# 2. Root folder, matched by path.
roots=$(rq "rootfolder" /rootfolder)
if jq -e 'any(.[]; .path == "/library/movies")' <<<"$roots" >/dev/null; then
  echo "movies: root folder present"
else
  jq -cn '{path: "/library/movies"}' | rq "rootfolder create" /rootfolder -X POST --data-binary @- >/dev/null
  echo "movies: root folder created"
fi

# 3. Create-once settings, applied once per settings version (see $stamp).
#    config_put <label> <path> <jq filter>: GET the singleton, change, PUT back.
config_put() {
  local label=$1 path=$2 filter=$3 cur id
  cur=$(rq "$label" "$path")
  id=$(jq -r '.id' <<<"$cur")
  jq -c "$filter" <<<"$cur" | rq "$label update" "$path/$id" -X PUT --data-binary @- >/dev/null
  echo "movies: $label applied"
}
if [[ -e $stamp ]]; then
  echo "movies: create-once settings already applied ($(basename "$stamp"))"
else
  # Media management: deletions stay deletions, hardlinks, no extras.
  config_put "media management" /config/mediamanagement '
    .autoUnmonitorPreviouslyDownloadedMovies = true | .recycleBin = "" | .deleteEmptyFolders = true
    | .copyUsingHardlinks = true | .rescanAfterRefresh = "always" | .minimumFreeSpaceWhenImporting = 2048
    | .skipFreeSpaceCheckWhenImporting = false | .importExtraFiles = false | .extraFileExtensions = ""'
  # Naming: rename on import; the TMDb id in the folder name lets Jellyfin match without guessing.
  config_put "naming" /config/naming '
    .renameMovies = true | .replaceIllegalCharacters = true
    | .movieFolderFormat = "{Movie Title} ({Release Year}) [tmdbid-{TmdbId}]"'
  # Completed-download handling.
  config_put "download client config" /config/downloadclient '
    .enableCompletedDownloadHandling = true | .checkForFinishedDownloadInterval = 1 | .autoRedownloadFailed = true'
  # Size caps that keep the data disk from filling: 68 MB per minute (about 8 GB
  # per film) for the 1080p qualities; a quality whose minimum is above the cap
  # (Remux) is left alone, the profile below refuses it anyway.
  rq "qualitydefinition" /qualitydefinition | jq -c '
    map(if (.quality.name | IN("HDTV-1080p","WEBDL-1080p","WEBRip-1080p","Bluray-1080p","Remux-1080p"))
           and ((.minSize // 0) <= 68)
        then .maxSize = 68 | .preferredSize = ([([55, (.minSize // 0)] | max), 68] | min)
        else . end)' \
    | rq "qualitydefinition update" /qualitydefinition/update -X PUT --data-binary @- >/dev/null
  echo "movies: quality sizes applied"
  # Quality profile "HD-1080p" without Remux; cutoff at WEB 1080p so a WEB
  # release is not replaced by a larger Bluray one.
  profile=$(rq "qualityprofile" /qualityprofile | jq -c '[.[] | select(.name == "HD-1080p")][0] // empty')
  [[ -n $profile ]] || { echo "FAIL movies quality profile HD-1080p not found" >&2; exit 1; }
  jq -c '
    .items |= map(if .quality.name? == "Remux-1080p" then .allowed = false else . end)
    | ([.items[] | select(.allowed) | select(.quality.name? == "WEBDL-1080p" or any(.items[]?; .quality.name == "WEBDL-1080p"))
        | (if (.items | length) > 0 then .id else .quality.id end)][0]) as $web
    | if $web != null then .cutoff = $web else . end' <<<"$profile" \
    | rq "qualityprofile update" "/qualityprofile/$(jq -r '.id' <<<"$profile")" -X PUT --data-binary @- >/dev/null
  echo "movies: quality profile HD-1080p applied"
  touch "$stamp"
fi

# One line per login, consumed by `bin/spielhaus secrets show` (no values).
echo "CREDENTIAL movies https://<host>/movies/ ${MOVIES_USER} MOVIES_PASSWORD"

# Reached only when everything above succeeded (set -e).
touch "$marker"
echo "movies: wired"
