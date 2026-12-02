#!/usr/bin/env bash
# rooms/koreader/tools/reader.sh — run on the SERVER, as the server's
# account: asks the KOReader room about KOReader, or starts, stops or
# restarts it, through the service door with the room's key.
#   bash rooms/koreader/tools/reader.sh status    its state, the build, what was handed in
#   bash rooms/koreader/tools/reader.sh restart   close KOReader and start it again
#                                                 (after a plugin, a dictionary or a
#                                                 font was handed in)
#   bash rooms/koreader/tools/reader.sh start | stop
# KOReader starts by itself when the room's page is opened and is closed
# when nobody has looked for a while, so `start` is rarely needed. The key
# reaches curl through a header file, never on a command line; the answer
# holds states, the build's version and counts, never a name from the
# library.
set -euo pipefail
cd "$(dirname "$0")/../../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
base="http://127.0.0.1:8083/koreader"
kcurl() { curl -sS -m 60 -H @<(printf 'Authorization: Bearer %s\n' "${KOREADER_API_KEY:-}") "$@"; }

case ${1:-} in
  status)
    kcurl "$base/api/status" | jq -r '"koreader: \(.state)\(if .exit != null then " (last exit code \(.exit), ended by \(.by))" else "" end); build \(.pin.version | if . == "" then "none" else . end); handed in: \(.handed.plugins | join(" ") | if . == "" then "no plugin" else . end), \(.handed.dictionaries) dictionary folder(s), \(.handed.fonts) font entr(ies); pages open: \(.viewers)"'
    ;;
  start|stop|restart)
    kcurl -X POST -H 'Content-Type: application/json' --data "{\"do\":\"$1\"}" "$base/api/reader" |
      jq -r '"koreader: \(.state // .sentence // "no answer")"'
    ;;
  *)
    sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
