#!/usr/bin/env bash
# rooms/series/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent. Through the service door (no identity header) it:
#   - applies the login from .env (SERIES_USER/SERIES_PASSWORD) with
#     PUT /api/v3/config/host when the .env password is not accepted yet;
#   - upserts the root folder /library/tv in Sonarr;
#   - on the first wiring only (no data/series/.wired): media management,
#     completed-download handling, naming, the 45 MB/min size caps and the
#     HD-1080p cutoff (create-once).
# It sets up no indexer and no download client: the operator adds those in
# Sonarr's own settings page.
# Secrets never reach a command line: the API key header comes from a
# process substitution, JSON bodies and passwords go through stdin, and jq
# reads secrets from the environment ($ENV). Never prints a secret.
# `wire.sh --rotate`: sets NEW_SERIES_PASSWORD as the login, exit 0.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/series"
api="$base/api/v3"
marker="data/series/.wired"

say() { echo "series: $*"; }
die() { echo "FAIL series $*" >&2; exit 1; }
req() { local k=$1; shift; curl -sS -m 60 -H @<(printf 'X-Api-Key: %s\n' "$k") "$@"; }   # req <key> <curl args...>
send() {                            # send <key> <METHOD> <url>, JSON body on stdin; prints the answer, on HTTP ≥ 300 only the error messages
  local k=$1 m=$2 u=$3 out code
  out=$(req "$k" -X "$m" -H 'Content-Type: application/json' --data-binary @- -w '\n%{http_code}' "$u") || { echo "FAIL series $m ${u#http://127.0.0.1:8083}: no answer" >&2; return 1; }
  code=${out##*$'\n'}; out=${out%$'\n'*}
  if [[ $code != 2?? ]]; then
    echo "FAIL series $m ${u#http://127.0.0.1:8083} HTTP $code: $(jq -r '[.. | .errorMessage? // empty] | join("; ")' <<<"$out" 2>/dev/null | cut -c1-300)" >&2
    return 1
  fi
  printf '%s\n' "$out"
}
status_code() { req "$1" -o /dev/null -w '%{http_code}' "$api/system/status" || true; }
login_ok() {                        # login_ok <user> <password>: Sonarr's Forms login accepts it (302 back to /series/, not to login?...loginFailed)
  local out
  out=$(printf '%s' "$2" | curl -sS -m 20 -o /dev/null -w '%{http_code} %{redirect_url}' \
    --data-urlencode "username=$1" --data-urlencode 'password@-' "$base/login?returnUrl=%2Fseries%2F" || true)
  [[ $out == 302\ * && $out != *loginFailed* && $out != */login* ]]
}
set_login() {                       # set_login <key> <password env name>: PUT /config/host with SERIES_USER and that password
  local k=$1 pv=$2 cur id
  cur=$(req "$k" -f "$api/config/host") || die "GET /config/host failed"
  id=$(jq -r '.id' <<<"$cur")
  jq --arg pv "$pv" '.username = $ENV.SERIES_USER | .password = $ENV[$pv] | .passwordConfirmation = $ENV[$pv]' <<<"$cur" \
    | send "$k" PUT "$api/config/host/$id" >/dev/null
}
cookie_key() {                      # the key the running Sonarr holds, read from initialize.json after a Forms login with the .env password
  local cookie
  cookie=$(printf '%s' "$SERIES_PASSWORD" | curl -sS -m 20 -o /dev/null -D - \
    --data-urlencode "username=$SERIES_USER" --data-urlencode 'password@-' "$base/login?returnUrl=%2Fseries%2F" \
    | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: *\([^;]*\).*/\1/p' | paste -sd ';' - || true)
  [[ -n $cookie ]] || return 1
  curl -sS -m 20 -H @<(printf 'Cookie: %s\n' "$cookie") "$base/initialize.json" | jq -r '.apiKey // empty'
}

# `wire.sh --rotate`: the new login password arrives as NEW_SERIES_PASSWORD.
# `secrets rotate series` runs this before it regenerates SERIES_API_KEY, so
# .env still holds the key the running Sonarr accepts; if that key is refused
# all the same (an earlier rotation wrote .env but its `up` failed), the key
# is read from initialize.json after a login with the (still current) password.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_SERIES_PASSWORD:-} ]] || die "NEW_SERIES_PASSWORD not set"
  key=$SERIES_API_KEY
  if [[ $(status_code "$key") != 200 ]]; then
    key=$(cookie_key || true)
    [[ -n $key && $(status_code "$key") == 200 ]] || die "rotate: neither SERIES_API_KEY nor the login gives API access"
  fi
  set_login "$key" NEW_SERIES_PASSWORD
  say "login password changed"
  # Sonarr answered the PUT with 2xx, so it holds the new password: exit 0 even
  # if the check fails (the room contract, --rotate; secrets check reports it).
  login_ok "$SERIES_USER" "$NEW_SERIES_PASSWORD" || echo "WARN series the new password is set but the login check did not confirm it; bin/spielhaus secrets check reports it" >&2
  exit 0
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# Sonarr answers / with 302 to its login page.
answers() { code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || die "not reachable through Caddy after 120 s"
for _ in $(seq 1 30); do [[ $(status_code "$SERIES_API_KEY") == 200 ]] && break; sleep 2; done
[[ $(status_code "$SERIES_API_KEY") == 200 ]] || die "the API refuses SERIES_API_KEY (HTTP $(status_code "$SERIES_API_KEY")); run bin/spielhaus up series so the container gets the .env key"
key=$SERIES_API_KEY

# The login: Forms + Enabled come from the environment;
# user and password are applied only when the .env password is not accepted.
if ! login_ok "$SERIES_USER" "$SERIES_PASSWORD"; then
  set_login "$key" SERIES_PASSWORD
  login_ok "$SERIES_USER" "$SERIES_PASSWORD" || die "the .env login is not accepted after PUT /config/host"
  say "login applied from .env"
fi

# Root folder, by path (a trailing slash in the stored path counts as the same path).
rfs=$(req "$key" -f "$api/rootfolder") || die "GET /rootfolder failed"
if ! jq -e 'any(.[]; (.path | rtrimstr("/")) == "/library/tv")' <<<"$rfs" >/dev/null; then
  jq -n '{path: "/library/tv"}' | send "$key" POST "$api/rootfolder" >/dev/null || die "root folder /library/tv: create failed"
  say "root folder /library/tv created"
fi

# Create-once settings: applied on the first wiring only, so later changes in
# the UI survive.
if [[ ! -e $marker ]]; then
  put_config() {                    # put_config <path> <jq edit>: GET the singleton, edit, PUT it back by id
    local cur id
    cur=$(req "$key" -f "$api/$1") || die "GET $1 failed"
    id=$(jq -r '.id' <<<"$cur")
    jq "$2" <<<"$cur" | send "$key" PUT "$api/$1/$id" >/dev/null || die "PUT $1 failed"
  }
  # Deletion and disk rules.
  put_config config/mediamanagement '. + {autoUnmonitorPreviouslyDownloadedEpisodes: true, recycleBin: "",
    deleteEmptyFolders: true, copyUsingHardlinks: true, rescanAfterRefresh: "always",
    minimumFreeSpaceWhenImporting: 2048, skipFreeSpaceCheckWhenImporting: false,
    importExtraFiles: false, extraFileExtensions: ""}'
  # Completed-download handling (Sonarr 4 has no checkForFinishedDownloadInterval; set only if present).
  put_config config/downloadclient '.enableCompletedDownloadHandling = true | .autoRedownloadFailed = true
    | if has("checkForFinishedDownloadInterval") then .checkForFinishedDownloadInterval = 1 else . end'
  # Naming: rename episodes, series folders with the year (Jellyfin matches them reliably).
  put_config config/naming '.renameEpisodes = true | .replaceIllegalCharacters = true | .seriesFolderFormat = "{Series TitleYear}"'
  # Size caps that keep the data disk from filling: 45 MB per minute on the 1080p qualities, about 2 GB per episode.
  qd=$(req "$key" -f "$api/qualitydefinition") || die "GET qualitydefinition failed"
  printf '%s' "$qd" \
    | jq '[.[] | if (.quality.name | IN("HDTV-1080p", "WEBDL-1080p", "WEBRip-1080p", "Bluray-1080p", "Bluray-1080p Remux"))
                 then .maxSize = 45 | .preferredSize = ([.minSize, 35] | max) else . end]' \
    | send "$key" PUT "$api/qualitydefinition/update" >/dev/null || die "quality size caps failed"
  # Quality profile "HD-1080p": cutoff at WEB 1080p (the WEBDL-1080p item or the
  # group that holds it), so a WEB release is not replaced by a larger one
  # (it would only take more of the data disk).
  qp=$(req "$key" -f "$api/qualityprofile" | jq -c '[.[] | select(.name == "HD-1080p")][0] // empty') || die "GET qualityprofile failed"
  [[ -n $qp ]] || die "quality profile HD-1080p not found"
  jq -c '([.items[] | select(.allowed) | select(.quality.name? == "WEBDL-1080p" or any(.items[]?; .quality.name == "WEBDL-1080p"))
           | if ((.items // []) | length) > 0 then .id else .quality.id end][0]) as $web
         | if $web != null then .cutoff = $web else . end' <<<"$qp" \
    | send "$key" PUT "$api/qualityprofile/$(jq -r '.id' <<<"$qp")" >/dev/null || die "quality profile HD-1080p failed"
  say "media management, download handling, naming, size caps and quality profile applied (first wiring)"
fi

echo "CREDENTIAL series https://<host>/series/ ${SERIES_USER} SERIES_PASSWORD"
touch "$marker"
say "wired"
