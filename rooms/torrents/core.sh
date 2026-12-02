#!/usr/bin/env bash
# shellcheck disable=SC2015  # pass and failed only print, so A && pass || failed is safe here
# rooms/torrents/core.sh — the room's own part in the leak tests (`test core`),
# run by the server's command as the server's account. qBittorrent is the one
# program of the house that must never talk beside the VPN, so the proof that
# it is bound to the tunnel's interface, and that it finds its way again after
# the VPN was stopped, belongs to the leak tests.
#
#   core.sh            item 8: qBittorrent is bound to tun0
#   core.sh --before   right before the tunnel's VPN is stopped (--full): notes
#                      qBittorrent's newest log line, so that only a line
#                      logged after the restart counts
#   core.sh --after    after the VPN came back: qBittorrent is connected again,
#                      logged a new listening line, and a public test
#                      torrent with a web seed makes progress; then that
#                      torrent goes with its files
#
# Prints PASS, FAIL and SKIP lines only. It asks through the service door
# (127.0.0.1:8083), which qBittorrent takes for its own machine, and reads no
# secret.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1          # repository root
api=http://127.0.0.1:8083/torrents/api/v2
mark=.generated/counters/torrents-core-logid
ask() { curl -s -m "${ASK_SECONDS:-10}" -H 'Host: 127.0.0.1:8080' "$@" 2>/dev/null || true; }
pass() { echo "PASS torrents $1"; }
failed() { echo "FAIL torrents $1"; }
running() { [[ $(docker inspect -f '{{.State.Running}}' spielhaus-torrents 2>/dev/null) == true ]]; }

case ${1:-} in
  '')
    running || { echo "SKIP torrents 8: the room is not running"; exit 0; }
    [[ $(ask "$api/app/preferences" | jq -r '.current_network_interface // ""' 2>/dev/null) == tun0 ]] \
      && pass "8: qBittorrent is bound to tun0" || failed "8: qBittorrent current_network_interface is not tun0"
    ;;
  --before)
    rm -f "$mark"
    running || exit 0
    id=$(ask "$api/log/main?last_known_id=-1" | jq -r 'map(.id) | max // -1' 2>/dev/null || true)
    if [[ $id =~ ^-?[0-9]+$ ]]; then mkdir -p "${mark%/*}"; echo "$id" > "$mark"; fi
    ;;
  --after)
    running || { echo "SKIP torrents 5: the room is not running"; exit 0; }
    sleep 20
    out=$(ask "$api/transfer/info")
    [[ -n $out && $(jq -r '.connection_status // ""' <<<"$out" 2>/dev/null) != disconnected ]] \
      && pass "5: qBittorrent is connected again" || failed "5: qBittorrent reports disconnected after the VPN restart"
    id=$(cat "$mark" 2>/dev/null || true); rm -f "$mark"
    if [[ ! $id =~ ^-?[0-9]+$ ]]; then failed "5: qBittorrent's log could not be read before the VPN stop"
    else
      ask "$api/log/main?last_known_id=$id" | jq -e 'map(.message // "") | any(test("listening on"; "i"))' >/dev/null 2>&1 \
        && pass "5: qBittorrent logged a new listening line after the restart" || failed "5: qBittorrent logged no listening line after the VPN restart"
    fi
    # a public test torrent with a web seed and freely licensed content (no category): the web seed lets it
    # progress without any peer, so it must within 60 s; then it goes with its files
    th=dd8255ecdc7ca55fb0bbf81323d87062db1f6d1c; tu=https://webtorrent.io/torrents/big-buck-bunny.torrent; got=0
    ASK_SECONDS=20 ask -o /dev/null -X POST "$api/torrents/delete" --data-urlencode "hashes=$th" --data-urlencode deleteFiles=true
    code=$(ASK_SECONDS=20 ask -o /dev/null -w '%{http_code}' -X POST "$api/torrents/add" --data-urlencode "urls=$tu")
    if [[ $code == 200 || $code == 202 ]]; then
      for _ in $(seq 20); do
        sleep 3
        ask "$api/torrents/info?hashes=$th" | jq -e '.[0].downloaded > 0' >/dev/null 2>&1 && { got=1; break; }
      done
      ((got)) && pass "5: the web-seeded test torrent made progress after the restart" || failed "5: the web-seeded test torrent made no progress within 60 s"
    else failed "5: the web-seeded test torrent could not be added (HTTP $code)"; fi
    code=$(ASK_SECONDS=20 ask -o /dev/null -w '%{http_code}' -X POST "$api/torrents/delete" --data-urlencode "hashes=$th" --data-urlencode deleteFiles=true)
    [[ $code == 200 ]] || failed "5: the test torrent could not be deleted (HTTP $code): delete it in the torrents room"
    ;;
  *) echo "usage: $0 [--before|--after]" >&2; exit 2 ;;
esac
exit 0
