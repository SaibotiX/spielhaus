#!/usr/bin/env bash
# rooms/usenet/wire.sh — runs after every `up`, once the room is healthy.
# Idempotent: re-applies the settings Spielhaus owns through SABnzbd's API
# (host whitelist from the current .env, retention, the History Archive off,
# disk thresholds, telemetry off, the cleanup list, what makes a fake post
# fail at once, the six categories; the
# local ranges, which that API cannot change, are only checked), so a
# value changed later propagates on the next `wire`. It enters no server:
# the operator adds their own in SABnzbd's settings page. All calls go through the service door as
# POST form data (the keys never travel in a URL); every key and password
# reaches curl through a file descriptor (`name@<(printf ...)`), never its
# command line. Never prints a secret.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/usenet"
marker="data/usenet/.wired"
key=$USENET_API_KEY
api() { curl -sS -m 30 -X POST "$base/api" --data-urlencode "apikey@"<(printf '%s' "$key") --data-urlencode "output=json" "$@"; }   # api <--data-urlencode ...>
# set_misc <keyword> <value>: one [misc] setting. When SABnzbd answers with a list
# (host_whitelist, local_ranges), it must equal the value sent, apart from spaces
# around commas, a trailing comma and letter case, or the value was refused: FAIL.
# The value reaches jq through its environment, never its command line.
set_misc() {
  local out
  # shellcheck disable=SC2015  # either step failing is a FAIL
  out=$(api --data-urlencode "mode=set_config" --data-urlencode "section=misc" --data-urlencode "keyword=$1" --data-urlencode "value@"<(printf '%s' "$2")) \
    && MISC_VALUE=$2 jq -e --arg k "$1" 'def norm: ascii_downcase | sub("^\\s+"; "") | sub("\\s+$"; "") | gsub("\\s*,\\s*"; ",") | sub(",$"; "");
         .config and (.config.misc[$k] | type != "array" or (join(",") | norm) == (env.MISC_VALUE | norm))' <<<"$out" >/dev/null \
    || { echo "FAIL usenet set_config misc $1" >&2; exit 1; }
}

# `wire.sh --rotate`: new password and keys from the environment (NEW_USENET_PASSWORD,
# NEW_USENET_API_KEY, NEW_USENET_NZB_KEY), applied with the old key, then a restart.
# The API key goes last: until then the .env key still works, so a failure
# before it leaves a re-run possible. If the api_key call itself reports a
# failure, the new key is probed: when SABnzbd answers to it, the key was
# applied and the branch exits 0 so all three values reach .env
# (the room contract, --rotate).
if [[ "${1:-}" == "--rotate" ]]; then
  [[ -n ${NEW_USENET_PASSWORD:-} ]] && set_misc password "$NEW_USENET_PASSWORD"
  [[ -n ${NEW_USENET_NZB_KEY:-} ]] && set_misc nzb_key "$NEW_USENET_NZB_KEY"
  if [[ -n ${NEW_USENET_API_KEY:-} ]]; then
    if ! api --data-urlencode "mode=set_config" --data-urlencode "section=misc" --data-urlencode "keyword=api_key" \
        --data-urlencode "value@"<(printf '%s' "$NEW_USENET_API_KEY") | jq -e '.config' >/dev/null; then
      key=$NEW_USENET_API_KEY
      api --data-urlencode "mode=queue" | jq -e '.queue' >/dev/null || { echo "FAIL usenet set_config misc api_key" >&2; exit 1; }
      echo "usenet: the api_key call reported a failure, but SABnzbd answers to the new key"
    fi
    key=$NEW_USENET_API_KEY
  fi
  api --data-urlencode "mode=restart" >/dev/null || true
  echo "usenet: password and keys changed, SABnzbd restarting"
  exit 0
fi

# Wait until the room answers through Caddy (max 120 s), then fail loudly.
answers() { code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$base/api?mode=version&output=json" || true); [[ $code == 200 ]]; }
for _ in $(seq 1 60); do
  answers && break
  sleep 2
done
answers || { echo "FAIL usenet not reachable through Caddy after 120 s" >&2; exit 1; }

# The seed must have been read: the .env key is accepted.
api --data-urlencode "mode=queue" | jq -e '.queue' >/dev/null || { echo "FAIL usenet the API key from .env is not accepted: the seed was not read" >&2; exit 1; }

# Settings Spielhaus owns, re-applied every run.
set_misc host_whitelist "${SPIELHAUS_HOST}, tunnel, spielhaus-usenet,"
# SABnzbd 5.1.3's API never changes local_ranges (the setting is protected;
# set_config answers with the unchanged list), so this call
# checks the list rather than setting it: the seed writes the four ranges (the
# gateway, Caddy, the tailnet's IPv4 and IPv6 ranges) at the first start, and a
# change to a running instance goes into data/usenet/sabnzbd.ini with the room
# stopped.
set_misc local_ranges "172.29.1.1/32, 172.29.1.2/32, 100.64.0.0/10, fd7a:115c:a1e0::/48,"
set_misc inet_exposure 0
set_misc history_retention_option days-delete
set_misc history_retention_number 7
set_misc disable_archive 1
set_misc download_free 12G
set_misc complete_free 12G
set_misc check_new_rel 0
set_misc url_base /usenet
# Release notes and checksum files are deleted after post-processing: they never
# belong in a library folder.
set_misc cleanup_list "nfo, sfv, srr, nzb,"
# A fake post fails at once instead of standing in the queue. Two kinds reach
# the indexers under the name of a real release: an archive locked with a
# password nobody gives (SABnzbd's default is to pause such a job and wait for
# a person, so it would stand there "paused" until a wait gave up), and a post whose
# archive holds a program instead of a film. Both are aborted when the
# client sees them, which is while the download runs: the job fails, its store
# blocklists the release and takes the next one by itself. A password that
# comes with the post (in its name or its description) still opens it.
set_misc pause_on_pwrar 2
set_misc unwanted_extensions "exe, scr, com, bat, cmd, pif, lnk, msi, msp, vbs, vbe, js, jse, wsf, wsh, ps1, hta, cpl, reg, jar, dll,"
set_misc action_on_unwanted_extensions 2

# The six categories: the four store categories save into their own directory
# under complete_dir; manga saves straight into the manga library, where a job
# grabbed on the indexers room's search page is shown by the read room;
# inbox saves straight into the library's inbox, which the
# files room shows: what the butler grabs for no store (through the client
# "SABnzbd inbox" the user connects in the indexers app). It is tied to no
# kind of the indexers, so nothing
# lands there by itself. The dir of each is Spielhaus-owned.
category() {                        # category <name> <dir> <indexer categories>
  api --data-urlencode "mode=set_config" --data-urlencode "section=categories" --data-urlencode "name=$1" \
      --data-urlencode "dir=$2" --data-urlencode "newzbin=$3" --data-urlencode "pp=3" --data-urlencode "script=None" --data-urlencode "priority=0" \
    | jq -e '.config' >/dev/null || { echo "FAIL usenet category $1" >&2; exit 1; }
}
category movies movies movies
category tv tv tv
category music music audio
category books books books
category manga /library/manga/mangas comics
category inbox /library/inbox ""

echo "CREDENTIAL usenet https://<host>/usenet/ ${USENET_USER} USENET_PASSWORD"
touch "$marker"
echo "usenet: settings applied"
