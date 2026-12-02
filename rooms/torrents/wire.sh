#!/usr/bin/env bash
# rooms/torrents/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent: creates the four store categories and the category inbox with
# their save paths and re-applies the seed's preferences through the WebUI
# API (the call must carry the seed values, or qBittorrent resets them), and
# with them the two that keep a download from starting over: plain reads and
# writes instead of memory-mapped files, and the progress saved every five
# minutes (see below; the client is restarted once when the first of them is
# new, because it reads that one only when it starts). One more keeps the
# library clean: the kinds of file that are never fetched (REFUSED below).
# It adds no tracker, no feed and no torrent: what the client fetches is
# the operator's to add in its own page. Every request goes through the service
# door with `Host: 127.0.0.1:8080` and no Origin or Referer (qBittorrent's
# host-header check); it arrives from Caddy's whitelisted
# address, so no login is needed. Never prints a secret; the new password of
# --rotate reaches jq through the environment and curl through a file
# descriptor, never a command line.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/torrents"
marker="data/torrents/.wired"
iomark="data/torrents/.disk-io-plain"     # the client was started with plain reads and writes
q() { curl -sS -m 20 -H 'Host: 127.0.0.1:8080' "$@"; }        # every call: the Host qBittorrent expects

# `wire.sh --rotate`: the new WebUI password from the environment (NEW_TORRENTS_PASSWORD).
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_TORRENTS_PASSWORD:-} ]] || { echo "FAIL torrents NEW_TORRENTS_PASSWORD not set" >&2; exit 1; }
  q -f -o /dev/null -X POST "$base/api/v2/app/setPreferences" --data-urlencode "json@"<(jq -cn '{web_ui_password: env.NEW_TORRENTS_PASSWORD}')
  echo "torrents: WebUI password changed"
  exit 0
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
answers() { code=$(q -o /dev/null -w '%{http_code}' "$base/" || true); [[ $code =~ ^([23][0-9][0-9]|401)$ ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL torrents not reachable through Caddy after 120 s" >&2; exit 1; }

# The seed must have been read: the WebUI user is the .env user.
prefs=$(q -f "$base/api/v2/app/preferences")
[[ $(jq -r '.web_ui_username' <<<"$prefs") == "$TORRENTS_USER" ]] || { echo "FAIL torrents the WebUI user is not the .env user: the seed was not read" >&2; exit 1; }

# Categories with their save paths (409 = exists). The four of the stores save
# beside each other in the download folder, where the stores take a finished
# download into the library as a second name for the same file. The category
# inbox is for what no store fetches (the qBittorrent client the user connects
# in the indexers app): it saves into the library's inbox, which the files
# room shows. An existing category gets its path set again, so a path changed
# by hand does not send downloads where no room shows them.
category() {                              # category <name> <save path>
  local code
  code=$(q -o /dev/null -w '%{http_code}' -X POST "$base/api/v2/torrents/createCategory" \
    --data-urlencode "category=$1" --data-urlencode "savePath=$2" || true)
  [[ $code == 409 ]] && code=$(q -o /dev/null -w '%{http_code}' -X POST "$base/api/v2/torrents/editCategory" \
    --data-urlencode "category=$1" --data-urlencode "savePath=$2" || true)
  [[ $code == 200 ]] || { echo "FAIL torrents category $1: HTTP $code" >&2; exit 1; }
}
for cat in movies tv music books; do category "$cat" "/library/downloads/torrents/$cat"; done
category inbox /library/inbox

# The seed's values, re-applied: encryption 1 included,
# no log file on disk (it names torrents; test core reads the in-memory log),
# and no run-a-program hook (autorun off).
#
# disk_io_type 3 ("Simple pread/pwrite") and save_resume_data_interval 5:
# with the default, memory-mapped files, a fast download can fill the room's
# memory limit (compose.yaml: 1024m) faster than the disk takes the data, the
# kernel kills the client inside its container, and the client comes back
# with the progress it had last saved (once an hour by default): a download
# falls back to its start again and again. Plain reads and writes go through
# the page cache, which the kernel writes out and frees under that limit;
# and should the client die, five minutes are lost, not the
# download.
q -f -o /dev/null -X POST "$base/api/v2/app/setPreferences" --data-urlencode 'json={"upnp":false,"dht":true,"pex":true,"lsd":false,"encryption":1,"anonymous_mode":true,"max_ratio_enabled":true,"max_ratio":1,"max_seeding_time_enabled":true,"max_seeding_time":4320,"max_inactive_seeding_time_enabled":true,"max_inactive_seeding_time":1440,"max_ratio_act":0,"queueing_enabled":true,"max_active_downloads":3,"max_active_torrents":8,"listen_port":6881,"random_port":false,"current_network_interface":"tun0","file_log_enabled":false,"autorun_enabled":false,"autorun_on_torrent_added_enabled":false,"disk_io_type":3,"save_resume_data_interval":5}'
now=$(q -f "$base/api/v2/app/preferences")
[[ $(jq -r '.disk_io_type' <<<"$now") == 3 && $(jq -r '.save_resume_data_interval' <<<"$now") == 5 ]] \
  || { echo "FAIL torrents the client did not take disk_io_type 3 and save_resume_data_interval 5 (it says $(jq -c '[.disk_io_type, .save_resume_data_interval]' <<<"$now"))" >&2; exit 1; }

# REFUSED: kinds of file the client never fetches, whatever torrent holds
# them (their names, one pattern per line): executable programs and
# scripts. The house fetches things to watch, hear and read; a program
# inside such a torrent is a fake or worse, and it would lie in the library,
# one click away on any computer. The rest of the torrent is fetched as usual.
REFUSED='*.exe
*.scr
*.com
*.bat
*.cmd
*.pif
*.lnk
*.msi
*.msp
*.vbs
*.vbe
*.js
*.jse
*.wsf
*.wsh
*.ps1
*.hta
*.cpl
*.reg
*.jar
*.dll'
export REFUSED                            # read by jq from its environment
q -f -o /dev/null -X POST "$base/api/v2/app/setPreferences" --data-urlencode "json@"<(jq -cn \
  '{excluded_file_names_enabled: true, excluded_file_names: env.REFUSED}')
now=$(q -f "$base/api/v2/app/preferences")
[[ $(jq -r '.excluded_file_names_enabled' <<<"$now") == true && $(jq -r '.excluded_file_names // "" | split("\n") | map(select(. != "")) | length' <<<"$now") == $(grep -c . <<<"$REFUSED") ]] \
  || { echo "FAIL torrents the client did not take the kinds of file it must never fetch (excluded_file_names_enabled says $(jq -c '.excluded_file_names_enabled' <<<"$now"))" >&2; exit 1; }

# The disk mode is read when the client starts. Until it has been started
# once with the new one (the marker), restart it: a stop within the grace
# period saves every torrent's progress first.
if [[ ! -e $iomark ]]; then
  docker restart -t 60 spielhaus-torrents >/dev/null
  for _ in $(seq 1 60); do
    sleep 2
    answers && break
  done
  answers || { echo "FAIL torrents not reachable through Caddy after its restart for the disk mode" >&2; exit 1; }
  mode=''
  for _ in $(seq 1 15); do                 # the page answers a moment before the API does
    mode=$(q "$base/api/v2/app/preferences" 2>/dev/null | jq -r '.disk_io_type // empty' 2>/dev/null || true)
    [[ -n $mode ]] && break
    sleep 2
  done
  [[ $mode == 3 ]] || { echo "FAIL torrents after its restart the client says disk_io_type '${mode:-nothing}', not 3" >&2; exit 1; }
  touch "$iomark"
  echo "torrents: note: the client was restarted once to write with plain reads and writes (no memory-mapped files)"
fi

echo "CREDENTIAL torrents https://<host>/torrents/ ${TORRENTS_USER} TORRENTS_PASSWORD"
touch "$marker"
echo "torrents: categories and preferences applied"
