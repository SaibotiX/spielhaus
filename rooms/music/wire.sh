#!/usr/bin/env bash
# rooms/music/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent, all through the service door (no identity header):
#   - sets the Lidarr login (MUSIC_USER / MUSIC_PASSWORD) through PUT /config/host
#     when the .env password is not already accepted;
#   - on the first wiring only (no data/music/.wired): quality profile
#     "Standard" with cutoff MP3-320, media management,
#     completed-download handling and track renaming (create-once);
#   - root folder /library/music (matched by path), and at every `up` its two
#     monitor defaults "none": an artist Lidarr adds by itself is not wanted;
# It sets up no indexer and no download client: the operator adds those in
# Lidarr's own settings page.
# `--rotate` changes the login password to NEW_MUSIC_PASSWORD.
# Keys and passwords reach curl through file descriptors and jq through its
# environment, never a command line. Never prints a secret.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/music"
api="$base/api/v1"
marker="data/music/.wired"
key=$MUSIC_API_KEY                        # the key Lidarr is called with (see running_key for --rotate)

die() { echo "FAIL music $*" >&2; exit 1; }

# call <KEYVAR> <METHOD> <URL> [--data]: one API request with the key in the named
# variable (sent as a header file, not an argument); with --data the JSON body is
# read from stdin. Prints the response; on a non-2xx answer it dies with the code
# and the application's validation messages (they never contain values).
call() {                                  # the body stays in memory: some answers hold the key
  local kv=$1 method=$2 url=$3 out code msg
  local -a data=()
  [[ ${4:-} == --data ]] && data=(--data-binary @-)
  out=$(curl -sS -m 90 -w '\n%{http_code}' -X "$method" \
    -H @<(printf 'X-Api-Key: %s\n' "${!kv}") -H 'Content-Type: application/json' \
    "${data[@]+"${data[@]}"}" "$url" 2>/dev/null || true)
  code=${out##*$'\n'}; out=${out%$'\n'*}
  [[ $code =~ ^[0-9]{3}$ ]] || code=000
  if [[ $code != 2?? ]]; then
    msg=$(printf '%s' "$out" | jq -r 'if type == "array" then [.[].errorMessage? // empty] | join("; ") else (.message? // "") end' 2>/dev/null | cut -c1-240 || true)
    die "$method ${url#http://127.0.0.1:8083} answered HTTP $code${msg:+: $msg}"
  fi
  printf '%s\n' "$out"
}
lget() { call key GET "$api/$1"; }

# login_ok <VAR>: Lidarr's Forms login accepts MUSIC_USER with the password held in $VAR
# (a good login is a redirect with a session cookie, a bad one redirects to ...loginFailed=true).
login_ok() {
  local hdr
  hdr=$(curl -sS -m 20 -o /dev/null -D - -X POST "$base/login" \
    --data-urlencode "username=${MUSIC_USER}" --data-urlencode "password@"<(printf '%s' "${!1}") \
    --data-urlencode "rememberMe=on" 2>/dev/null | tr -d '\r' || true)
  grep -qiE '^HTTP/[0-9.]+ 30[0-9]' <<<"$hdr" && grep -qi '^set-cookie:' <<<"$hdr" && ! grep -qi '^location:.*loginfailed' <<<"$hdr"
}

# set_login <VAR>: user MUSIC_USER with the password held in $VAR, through the host config.
set_login() {
  local host id
  host=$(lget config/host)
  id=$(printf '%s' "$host" | jq -r '.id // 1')
  printf '%s' "$host" | jq -c --arg v "$1" '.username = $ENV.MUSIC_USER | .password = $ENV[$v] | .passwordConfirmation = $ENV[$v]
      | .authenticationMethod = "forms" | .authenticationRequired = "enabled"' \
    | call key PUT "$api/config/host/$id" --data >/dev/null
}

# patch <what> <get path> <put path> <jq filter>: GET one object, apply the filter,
# PUT it back (with its id) only if something changed.
patch() {
  local cur new id
  cur=$(lget "$2")
  new=$(printf '%s' "$cur" | jq -c "$4")
  [[ $(printf '%s' "$cur" | jq -S .) == "$(printf '%s' "$new" | jq -S .)" ]] && return 0
  id=$(printf '%s' "$cur" | jq -r '.id')
  printf '%s' "$new" | call key PUT "$api/$3/$id" --data >/dev/null
  echo "music: $1 set"
}

# The key the running Lidarr accepts. `secrets rotate music` calls --rotate
# before it regenerates MUSIC_API_KEY, so .env normally holds the key the
# container runs with; if that key is refused all the same (an earlier
# rotation wrote .env but its `up` failed), the key is read from the UI's
# bootstrap file initialize.json after a Forms login with the (still
# unchanged) .env password. The key stays in this process.
key_works() { [[ $(curl -s -o /dev/null -m 20 -w '%{http_code}' -H @<(printf 'X-Api-Key: %s\n' "$key") "$api/system/status" || true) == 200 ]]; }
running_key() {
  key_works && return 0
  local jar k=""
  jar=$(mktemp)
  curl -sS -m 20 -o /dev/null -c "$jar" -X POST "$base/login" --data-urlencode "username=${MUSIC_USER}" \
    --data-urlencode "password@"<(printf '%s' "$MUSIC_PASSWORD") --data-urlencode "rememberMe=on" 2>/dev/null || true
  k=$(curl -sS -m 20 -b "$jar" "$base/initialize.json" 2>/dev/null | grep -oE "apiKey\"?[[:space:]]*:[[:space:]]*[\"'][A-Za-z0-9]{20,}[\"']" | grep -oE '[A-Za-z0-9]{20,}' | head -1 || true)
  rm -f "$jar"
  [[ -n $k ]] || return 1
  key=$k
  key_works
}

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
# Lidarr answers / with a redirect to its login page.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || die "not reachable through Caddy after 120 s"

# `wire.sh --rotate`: the new login password from the environment (NEW_MUSIC_PASSWORD),
# applied with the same call as the first wiring; exit 0 once Lidarr answered the PUT
# with 2xx (it then holds the new password; the room contract, --rotate).
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_MUSIC_PASSWORD:-} ]] || die "NEW_MUSIC_PASSWORD not set"
  running_key || die "neither the .env key nor the .env login is accepted; nothing changed"
  set_login NEW_MUSIC_PASSWORD
  echo "music: login password changed"
  login_ok NEW_MUSIC_PASSWORD || echo "WARN music the new password is set but the login check did not confirm it; bin/spielhaus secrets check reports it" >&2
  exit 0
fi

# The API key from .env must be the one Lidarr runs with.
key_works || die "the API key from .env is refused (run bin/spielhaus up music so the container reads it)"

# The login: set it only when the .env password is not already accepted, so a
# normal wire never touches a working login.
if ! login_ok MUSIC_PASSWORD; then
  set_login MUSIC_PASSWORD
  login_ok MUSIC_PASSWORD || die "the login from .env is refused even after PUT /config/host"
  echo "music: login set from .env"
fi

# Create-once settings: only before the first complete wiring,
# so later changes in the UI survive.
if [[ ! -e $marker ]]; then
  # Quality "Standard" stops upgrading at MP3-320. The cutoff
  # is the item that holds MP3-320: the quality itself or the group it sits in.
  # Lidarr creates the profile on first start; looked up by name only here, so a
  # later rename in the UI never breaks wiring.
  qp=$(lget qualityprofile | jq -r 'first(.[] | select(.name == "Standard") | .id) // empty')
  [[ -n $qp ]] || die "the quality profile \"Standard\" is missing"
  # shellcheck disable=SC2016  # jq program, not shell
  patch "quality profile Standard (cutoff MP3-320)" "qualityprofile/$qp" qualityprofile '
    ([.items[] | select(.quality.name? == "MP3-320") | .quality.id] | first) as $q
    | ([.items[] | select(any(.items[]?; .quality.name? == "MP3-320")) | .id] | first) as $g
    | if $q != null then .cutoff = $q | .items |= map(if .quality.name? == "MP3-320" then .allowed = true else . end)
      elif $g != null then .cutoff = $g | .items |= map(if .id? == $g then .allowed = true else . end)
      else error("MP3-320 is not in the Standard profile") end'
  # Deletion and disk settings. Lidarr stores the empty
  # extraFileExtensions but reads an empty stored value back as its default
  # "srt"; importExtraFiles=false alone keeps extras out.
  patch "media management" config/mediamanagement config/mediamanagement '
    .autoUnmonitorPreviouslyDownloadedTracks = true | .recycleBin = "" | .deleteEmptyFolders = true
    | .copyUsingHardlinks = true | .rescanAfterRefresh = "always" | .minimumFreeSpaceWhenImporting = 2048
    | .skipFreeSpaceCheckWhenImporting = false | .importExtraFiles = false | .extraFileExtensions = ""
    | .watchLibraryForChanges = true'
  # Completed-download handling (Lidarr has no checkForFinishedDownloadInterval; set it only if present).
  patch "completed-download handling" config/downloadclient config/downloadclient '
    .enableCompletedDownloadHandling = true | .autoRedownloadFailed = true
    | if has("checkForFinishedDownloadInterval") then .checkForFinishedDownloadInterval = 1 else . end'
  patch "track renaming" config/naming config/naming '.renameTracks = true'
fi

# Root folder, matched by path. Its default profiles: "Standard", or the first
# one Lidarr lists when it has been renamed (the same shape as movies and series).
# Its two monitor defaults are the house's, set at every `up`: Lidarr watches the
# folder and adds by itself the artist of a file it finds there, with these
# defaults. With "all" one song moved into music/ by hand would bring its artist in
# with every album wanted, and the room takes wanted albums by itself. With
# "none" such an artist is listed and nothing of it
# is fetched until somebody wants it.
rf=$(lget rootfolder | jq -r 'first(.[] | select(.path == "/library/music" or .path == "/library/music/") | .id) // empty')
if [[ -z $rf ]]; then
  qp=$(lget qualityprofile | jq -r '(first(.[] | select(.name == "Standard") | .id) // first(.[].id)) // empty')
  mp=$(lget metadataprofile | jq -r '(first(.[] | select(.name == "Standard") | .id) // first(.[].id)) // empty')
  [[ -n $qp && -n $mp ]] || die "Lidarr lists no quality or metadata profile"
  jq -nc --argjson qp "$qp" --argjson mp "$mp" '{name: "Music", path: "/library/music",
      defaultQualityProfileId: $qp, defaultMetadataProfileId: $mp, defaultMonitorOption: "none",
      defaultNewItemMonitorOption: "none", defaultTags: []}' \
    | call key POST "$api/rootfolder" --data >/dev/null
  echo "music: root folder /library/music created"
else
  patch "root folder: an artist found by a file is not wanted" "rootfolder/$rf" rootfolder '
    .defaultMonitorOption = "none" | .defaultNewItemMonitorOption = "none"'
fi

echo "CREDENTIAL music https://<host>/music/ ${MUSIC_USER} MUSIC_PASSWORD"

# Reached only when everything above succeeded (set -e).
touch "$marker"
echo "music: wired (login, profiles, root folder)"
