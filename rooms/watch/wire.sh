#!/usr/bin/env bash
# rooms/watch/wire.sh — runs after every `up`, once the room is healthy.
# First run (no data/watch/.wired): Jellyfin's setup wizard by API, the user
# WATCH_USER with WATCH_PASSWORD, then with its own token POST /Users/Password
# (revokes every other token), GET /Auth/Keys must be empty, every device that
# is not its own is deleted, and exactly one user may exist.
# The first run also sets the activity log retention to 7 days once
# (set once; later changes in the dashboard stay).
# Every run: proves the .env login (POST /Users/AuthenticateByName with the
# fixed DeviceId below), creates the libraries Movies and Series if missing
# (create-once) and re-applies the settings Spielhaus owns, posting only what
# differs: PluginRepositories [], no external content in suggestions, CPU-only
# encoding, EnableContentDeletion for the user. None of these calls signs a
# device out; with the marker it never calls /Users/Password or DELETE
# /Devices. All calls go through the service door.
# Secrets never reach a command line: JSON bodies are built by jq from the
# environment and piped to curl; the token header is read from a pipe.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/watch"
marker="data/watch/.wired"
# Written right after this script created the first user (POST /Startup/User),
# so a run that fails later does not mistake its own user for someone else's
# (books' pattern).
first_user="data/watch/.first-user"
device="spielhaus-host"            # the fixed DeviceId of every host-side login (wire, test)
token=""
user_id=""

die() { echo "FAIL watch $*" >&2; exit 1; }
auth_hdr() { printf 'Authorization: MediaBrowser Client="Spielhaus", Device="host", DeviceId="%s", Version="1.0"%s\n' "$device" "${token:+, Token=\"$token\"}"; }
jf() { curl -sS -m 60 -H @<(auth_hdr) "$@"; }                       # every Jellyfin call
get() { jf -f "$base$1"; }                                          # get <path>: body, fails on non-2xx
send() { jf -o /dev/null -w '%{http_code}' -X "$1" -H 'Content-Type: application/json' --data-binary @- "$base$2" || true; }   # send <method> <path> < body: prints the HTTP code
must() { local code; code=$(send "$1" "$2"); [[ $code == 2?? ]] || die "$1 ${2%%\?*}: HTTP $code"; }   # must <method> <path> < body
login() {                          # login <VARIABLE holding the password>: sets token and user_id
  local out
  token=""
  out=$(jq -n --arg v "$1" '{Username: env.WATCH_USER, Pw: env[$v]}' \
    | jf -f -X POST -H 'Content-Type: application/json' --data-binary @- "$base/Users/AuthenticateByName") || return 1
  token=$(jq -r '.AccessToken // empty' <<<"$out")
  user_id=$(jq -r '.User.Id // empty' <<<"$out")
  [[ -n $token && -n $user_id ]]
}

# `wire.sh --rotate`: POST /Users/Password with the old .env value as CurrentPw
# and NEW_WATCH_PASSWORD as NewPw. Jellyfin revokes every
# other token of the user: every device signs in again afterwards. A 2xx
# answer means Jellyfin holds the new password: exit 0 (the room contract,
# --rotate), a refused login check is only a WARN. Without a 2xx the branch
# decides by the password Jellyfin now accepts and exits 1 only when the old
# one is certainly still in force.
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_WATCH_PASSWORD:-} ]] || die "NEW_WATCH_PASSWORD not set"
  if ! login WATCH_PASSWORD; then
    login NEW_WATCH_PASSWORD || die "the current .env password is refused; .env unchanged"
    echo "watch: the new password was already set in Jellyfin"
    exit 0
  fi
  code=$(jq -n '{CurrentPw: env.WATCH_PASSWORD, NewPw: env.NEW_WATCH_PASSWORD}' | send POST /Users/Password)
  if [[ $code == 2?? ]]; then
    echo "watch: password changed (every device signs in again)"
    login NEW_WATCH_PASSWORD || echo "WARN watch Jellyfin accepted the new password but refused it at the login check; see bin/spielhaus secrets check" >&2
    exit 0
  fi
  if login NEW_WATCH_PASSWORD; then
    echo "watch: password changed (every device signs in again)"
    exit 0
  fi
  if login WATCH_PASSWORD; then
    die "POST Users/Password: HTTP $code; the old password still works, nothing changed"
  fi
  die "POST Users/Password: HTTP $code and neither password logs in"
fi

# Wait until Jellyfin answers through Caddy (max 120 s), then fail loudly.
# /System/Info/Public is 200 only once the server has finished starting
# (the base path redirect answers earlier, so the root is not enough here).
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/System/Info/Public" || true); [[ $code == 200 ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || die "not reachable through Caddy after 120 s"

info=$(get /System/Info/Public) || die "GET System/Info/Public failed"
[[ $(jq -r '.Version // ""' <<<"$info") == 12.* ]] || die "the server is not Jellyfin 12.x"

if [[ ! -e "$marker" ]]; then
  # First run: the wizard. An already completed wizard without this script's marker or
  # the first-user stamp means someone else created the first user during the
  # first-run window. With the stamp (an earlier run created the user and
  # failed later) the user steps are skipped and the rest runs again.
  gone="someone else created the first user: wipe data/watch and re-run"
  if [[ ! -e "$first_user" ]]; then
    [[ $(jq -r '.StartupWizardCompleted' <<<"$info") == false ]] || die "$gone"
    jq -n '{ServerName: "spielhaus", UICulture: "en-US", MetadataCountryCode: "US", PreferredMetadataLanguage: "en"}' \
      | { code=$(send POST /Startup/Configuration); [[ $code == 2?? ]] || die "$gone (Startup/Configuration HTTP $code)"; }
    get /Startup/User >/dev/null || die "$gone (GET Startup/User)"          # initialises the first user; required before the POST
    jq -n '{Name: env.WATCH_USER, Password: env.WATCH_PASSWORD}' \
      | { code=$(send POST /Startup/User); [[ $code == 2?? ]] || die "$gone (Startup/User HTTP $code)"; }
    touch "$first_user"
  fi
  if [[ $(jq -r '.StartupWizardCompleted' <<<"$info") == false ]]; then
    jq -n '{EnableRemoteAccess: true}' | must POST /Startup/RemoteAccess
    must POST /Startup/Complete </dev/null
  fi
  login WATCH_PASSWORD || die "the .env login is refused right after the wizard"

  # Close the first-run window: re-set the password with the script's own token
  # (Jellyfin revokes every other token of the user), no API key may exist, no
  # other device may remain, and the user list is exactly the .env user.
  jq -n '{CurrentPw: env.WATCH_PASSWORD, NewPw: env.WATCH_PASSWORD}' | must POST /Users/Password
  keys=$(get /Auth/Keys) || die "GET Auth/Keys failed"
  [[ $(jq '(.Items // []) | length' <<<"$keys") == 0 ]] || die "an API key exists that wire.sh did not create: wipe data/watch and re-run"
  devices=$(get /Devices) || die "GET Devices failed"
  for id in $(jq -r --arg me "$device" '(.Items // [])[] | select(.Id != $me) | .Id | @uri' <<<"$devices"); do
    must DELETE "/Devices?id=$id" </dev/null
  done
  users=$(get /Users) || die "GET Users failed"
  [[ $(jq -c '[.[].Name]' <<<"$users") == "$(jq -cn '[env.WATCH_USER]')" ]] || die "$gone (a second user exists)"
  # Activity log kept 7 days, set once: the operator may change it later.
  cfg=$(get /System/Configuration) || die "GET System/Configuration failed"
  if jq -e 'has("ActivityLogRetentionDays")' <<<"$cfg" >/dev/null; then
    jq -c '.ActivityLogRetentionDays = 7' <<<"$cfg" | must POST /System/Configuration
  else
    echo "watch: note: ActivityLogRetentionDays not in this version's configuration; set the activity log retention by hand"
  fi
  echo "watch: first run done (wizard, password re-set, no API key, foreign devices removed)"
else
  # With the marker: prove the .env login; never /Users/Password or DELETE
  # /Devices. The password changes only through `bin/spielhaus secrets rotate watch`.
  login WATCH_PASSWORD || die "the .env login is refused (was the password changed in the app?)"
fi

# Libraries, create-once: Movies and Series with real-time monitoring, NFO and
# artwork saved beside the media, trickplay and chapter images off. A library
# counts as present when it has the name or already holds the folder (as in
# the read room), so one renamed in the UI is never created a second time.
libs=$(get /Library/VirtualFolders) || die "GET Library/VirtualFolders failed"
add_library() {                    # add_library <name> <collectionType> <path>
  local enc
  jq -e --arg n "$1" --arg p "$3" 'any(.[]; .Name == $n or ((.Locations // []) | index($p) != null))' <<<"$libs" >/dev/null && return 0
  enc=$(jq -rn --arg p "$3" '$p|@uri')
  jq -n '{LibraryOptions: {Enabled: true, EnableRealtimeMonitor: true, EnableInternetProviders: true,
      SaveLocalMetadata: true, MetadataSavers: ["Nfo"], AutomaticRefreshIntervalDays: 0,
      EnableChapterImageExtraction: false, ExtractChapterImagesDuringLibraryScan: false,
      EnableTrickplayImageExtraction: false, ExtractTrickplayImagesDuringLibraryScan: false,
      SaveTrickplayWithMedia: false}}' \
    | must POST "/Library/VirtualFolders?name=$1&collectionType=$2&paths=$enc&refreshLibrary=true"
  echo "watch: library $1 created"
}
add_library Movies movies /library/movies
add_library Series tvshows /library/tv

# Owned settings, re-applied on every run and posted only when they differ.
apply() {                          # apply <path> <jq filter>: GET, patch, POST back if changed
  local cur new
  cur=$(get "$1") || die "GET ${1#/} failed"
  new=$(jq -c "$2" <<<"$cur") || die "unexpected answer from ${1#/}"
  [[ $(jq -cS . <<<"$cur") == "$(jq -cS . <<<"$new")" ]] && return 0
  must POST "$1" <<<"$new"
  echo "watch: ${1#/} updated"
}
# No plugin repositories, no external content (trailers) in suggestions.
apply /System/Configuration '.PluginRepositories = [] | .EnableExternalContentInSuggestions = false'
# CPU-only encoding: no hardware acceleration, no tone mapping.
apply /System/Configuration/encoding '.HardwareAccelerationType = "none" | .EnableHardwareEncoding = false
  | .EnableTonemapping = false | .EnableVppTonemapping = false'
# The user may delete media. The policy endpoint replaces the
# whole policy, so the full object is read, patched and sent back.
user=$(get "/Users/$user_id") || die "GET Users/<id> failed"
policy=$(jq -c '.Policy' <<<"$user")
[[ $(jq -r '.IsAdministrator' <<<"$policy") == true ]] || die "the .env user is not an administrator"
if [[ $(jq -r '.EnableContentDeletion' <<<"$policy") != true ]]; then
  jq -c '.EnableContentDeletion = true' <<<"$policy" | must POST "/Users/$user_id/Policy"
  echo "watch: content deletion enabled for the user"
fi

echo "CREDENTIAL watch https://<host>/watch/ ${WATCH_USER} WATCH_PASSWORD"
touch "$marker"
echo "watch: wired"
