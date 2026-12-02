#!/usr/bin/env bash
# rooms/movies/tick.sh — the room's part on the machine, run with every heal
# (every two minutes) by the server's command, as the server's account. Once
# an hour it asks Radarr to look at its library folder again: a file deleted
# in the Watch room would otherwise stay "have" in this store.
#
# The time of the last asking is the stamp .generated/counters/rescan-movies;
# it is written only after Radarr took the command, so a failed try comes
# again with the next tick (and heal tells the operator once that the tick
# failed). The key reaches curl as a header read from a file descriptor,
# never in an argument. Prints nothing.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
stamp=.generated/counters/rescan-movies
now=$(date +%s); last=$(cat "$stamp" 2>/dev/null || true); [[ $last =~ ^[0-9]+$ ]] || last=0
(( now - last >= 3600 )) || exit 0
# only while the room is wired and healthy: an unhealthy store is heal's to report, an unwired one is not built yet
[[ -e data/movies/.wired ]] || exit 0
[[ $(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' spielhaus-movies 2>/dev/null) == healthy ]] || exit 0
set -a
# shellcheck disable=SC1091
. ./.env
set +a
[[ -n ${MOVIES_API_KEY:-} ]] || exit 1
curl -fsS -m 20 -o /dev/null -X POST "http://127.0.0.1:8083/movies/api/v3/command" -H @<(printf 'X-Api-Key: %s\n' "$MOVIES_API_KEY") \
  -H 'Content-Type: application/json' --data-binary '{"name":"RescanMovie"}'
mkdir -p "${stamp%/*}"; echo "$now" > "$stamp"
