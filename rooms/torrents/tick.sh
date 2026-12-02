#!/usr/bin/env bash
# rooms/torrents/tick.sh — the room's part on the machine, run with every heal
# (every two minutes) by the server's command, as the server's account: the
# disk guard. Downloads fill the data disk, which the other rooms share, and
# qBittorrent would fill it to the last byte.
#
#   below SPIELHAUS_DISK_LOW_GB free (12)   every downloading torrent is stopped
#                                           and its hash written down
#   above SPIELHAUS_DISK_OK_GB free (20)    exactly those are started again
#
# Both are whole gigabytes free on the disk that holds data/, set in .env or
# the environment (the numbers in brackets are the defaults when unset).
#
# A torrent stopped by hand stays stopped: it is never written down. The operator
# is told both times (bin/spielhaus notify). The list of what the guard
# stopped lies in .generated/counters/paused-by-disk, which is mounted into
# no container, so nothing a container writes can add a line there. The
# warnings at 85 and 92 percent are the server platform's own (`server disk`).
#
# Asks through the service door (127.0.0.1:8083), which qBittorrent takes for
# its own machine; reads no secret and prints nothing.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
# one numeric setting from .env (only that number is taken; no secret enters the script)
setting() { sed -nE "s/^$1=([0-9]+)[[:space:]]*$/\1/p" .env 2>/dev/null | tail -n 1 || true; }
low=${SPIELHAUS_DISK_LOW_GB:-$(setting SPIELHAUS_DISK_LOW_GB)}; low=${low:-12}
ok=${SPIELHAUS_DISK_OK_GB:-$(setting SPIELHAUS_DISK_OK_GB)}; ok=${ok:-20}
[[ $low =~ ^[0-9]+$ && $ok =~ ^[0-9]+$ ]] || exit 1
paused=.generated/counters/paused-by-disk
api=http://127.0.0.1:8083/torrents/api/v2
ask() { curl -fsS -m 20 -H 'Host: 127.0.0.1:8080' "$@"; }
# only while the room is wired and healthy: an unhealthy room is heal's to report
[[ -e data/torrents/.wired ]] || exit 0
[[ $(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' spielhaus-torrents 2>/dev/null) == healthy ]] || exit 0
avail=$(( $(df -B1 --output=avail data | tail -1) / 1073741824 ))
if (( avail < low )); then
  # filter=downloading also lists torrents stopped by hand (stoppedDL): those stay stopped and are never written down
  hashes=$(ask -X POST "$api/torrents/info" -d 'filter=downloading' | jq -r '.[] | select(.state != "stoppedDL") | .hash' 2>/dev/null | grep -E '^[0-9a-f]{40}$' | tr '\n' '|' | sed 's/|$//' || true)
  [[ -n $hashes ]] || exit 0
  n=$(tr '|' '\n' <<<"$hashes" | wc -l)
  if ! ask -o /dev/null -X POST "$api/torrents/stop" --data-urlencode "hashes=$hashes"; then
    bin/spielhaus notify "disk low: stop failed" "$avail GB free; no torrent was stopped" >/dev/null 2>&1 || true
    exit 1
  fi
  mkdir -p "${paused%/*}"; tr '|' '\n' <<<"$hashes" >> "$paused"
  bin/spielhaus notify "disk low" "$avail GB free (below $low GB): $n downloading torrent(s) stopped; they resume above $ok GB" >/dev/null 2>&1 || true
elif (( avail > ok )) && [[ -s $paused ]]; then
  hashes=$(grep -E '^[0-9a-f]{40}$' "$paused" | sort -u | tr '\n' '|' | sed 's/|$//' || true)
  [[ -z $hashes ]] || ask -o /dev/null -X POST "$api/torrents/start" --data-urlencode "hashes=$hashes"
  rm -f "$paused"
  bin/spielhaus notify "disk recovered" "$avail GB free again: the torrents the disk guard stopped were started" >/dev/null 2>&1 || true
fi
