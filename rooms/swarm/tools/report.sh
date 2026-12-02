#!/usr/bin/env bash
# rooms/swarm/tools/report.sh — the room's findings as text, on the server:
# what the notebook says about the measuring phase, for a terminal or a
# session that has no browser.
#
#   bash rooms/swarm/tools/report.sh [days]      (default 14)
#
# It asks the running room through the service door, with the room's key
# from .env (as a header file, never on a command line), and prints the
# findings' sentences and the numbers under them: the server with and
# without the crawl, the room's own containers with the limits to set, the
# other rooms that stood still more, the tunnel, the index and the quality
# counts. Numbers and room names only: no torrent's name, no hash, no
# address. Exit 1 when the room does not answer.
set -euo pipefail
cd "$(dirname "$0")/../../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
days=${1:-14}
[[ $days =~ ^[0-9]{1,2}$ ]] || { echo "usage: report.sh [days]" >&2; exit 2; }
base="http://127.0.0.1:8083/swarm/api"
kcurl() { curl -fsS -m 180 -H @<(printf 'Authorization: Bearer %s\n' "${SWARM_API_KEY:-}") "$@"; }
found=$(kcurl "$base/findings?days=$days") || { echo "report: the Swarm room does not answer (bin/spielhaus status)" >&2; exit 1; }
state=$(kcurl "$base/state") || state='{}'

jq -r '"== the Swarm room, generation \(.generation): the crawl \(.valve[0]) (\(.valve[1])), breaker \(.breaker.state), index \(((.latest.db_bytes // 0) + (.latest.wal_bytes // 0)) / 1048576 | floor) MB of \(.cap_bytes / 1048576 | floor) MB, about \(.latest.n_torrents // 0) torrents"' <<<"$state" 2>/dev/null || true
jq -r '"== hours measured in the last '"$days"' days: \(.hours.baseline) baseline, \(.hours.crawl) crawl, \(.hours.held) held; breaker opened \(.breaker.opened) time(s); fits: \(.fits)"' <<<"$found"
echo "== findings"
jq -r '.advice[] | "  [\(.level)] \(.about): \(.sentence)"' <<<"$found"
echo "== the server (before | with the crawl); before = $(jq -r 'if .before == "since_boot" then "the average since the server'"'"'s last boot (\(.house.baseline.hours / 24 | floor) days), memory as it was at the room'"'"'s first start" elif .before == "measured" then "the measured baseline" else "nothing to compare with yet" end' <<<"$found")"
jq -r '
  def mb: if . == null then "?" else (. / 1048576 | floor | tostring) + " MB" end;
  def n: if . == null then "?" else tostring end;
  .house as $h | [
    ["memory free, mean", ($h.baseline.mem_avail_mean | mb), ($h.crawl.mem_avail_mean | mb)],
    ["memory free, lowest", ($h.baseline.mem_avail_min | mb), ($h.crawl.mem_avail_min | mb)],
    ["swap in use, mean", ($h.baseline.swap_used_mean | mb), ($h.crawl.swap_used_mean | mb)],
    ["swap in use, highest", ($h.baseline.swap_used_max | mb), ($h.crawl.swap_used_max | mb)],
    ["all stood still for memory, % of time", ($h.baseline.stall_mem_full | n), ($h.crawl.stall_mem_full | n)],
    ["something waited for memory, %", ($h.baseline.stall_mem_some | n), ($h.crawl.stall_mem_some | n)],
    ["something waited for a processor, %", ($h.baseline.stall_cpu_some | n), ($h.crawl.stall_cpu_some | n)],
    ["something waited for the disk, %", ($h.baseline.stall_io_some | n), ($h.crawl.stall_io_some | n)],
    ["processors busy, %", ($h.baseline.cpu_busy | n), ($h.crawl.cpu_busy | n)],
    ["pages to and from swap a second", ($h.baseline.swap_pages_s | n), ($h.crawl.swap_pages_s | n)],
    ["processes ended for memory", ($h.baseline.oom_kills | n), ($h.crawl.oom_kills | n)]
  ][] | "  \(.[0]): \(.[1]) | \(.[2])"' <<<"$found"
echo "== the room's containers with the crawl (memory mean / highest ever, of it the programs' own; processors mean / highest; limit to set)"
jq -r '
  def mb: if . == null then "?" else (. / 1048576 | floor | tostring) + " MB" end;
  .room | to_entries[] | select(.value.crawl != null)
  | "  \(.key): \(.value.crawl.mem_mean | mb) / \([.value.crawl.peak, .value.crawl.mem_max] | max | mb), own \(.value.crawl.own_max | mb); \(.value.crawl.cores // "?") / \(.value.crawl.cores_max // "?"); \(if .value.suggest then "\(.value.suggest.mem_mb) MB, \(.value.suggest.pids) processes" else "?" end)"' <<<"$found"
echo "== the other containers: seconds an hour stood still for memory (before -> crawl), memory (before -> crawl)"
jq -r '
  def mb: if . == null then "?" else (. / 1048576 | floor | tostring) + " MB" end;
  .others | to_entries | map(select(.value.crawl != null))
  | sort_by(-((.value.crawl.stall_mem_s_hour // 0) - (.value.baseline.stall_mem_s_hour // 0)))[]
  | "  \(.key): \(.value.baseline.stall_mem_s_hour // "?") -> \(.value.crawl.stall_mem_s_hour // "?") s/h; \(.value.baseline.mem_mean | mb) -> \(.value.crawl.mem_mean | mb)\(if .value.crawl.lim then " of " + (.value.crawl.lim | mb) else "" end)"' <<<"$found"
echo "== the tunnel, the crawler, the index"
jq -r '
  def n: if . == null then "?" else tostring end;
  "  through the VPN with the crawl: \(.tunnel.crawl.mbit_down | n) down / \(.tunnel.crawl.mbit_up | n) up Mbit/s, busiest hour \(.tunnel.crawl.mbit_busiest_hour | n), \(.tunnel.crawl.gb_day | n) GB a day, \(.tunnel.crawl.packets_s | n) packets a second",
  "  connection table: up to \(.tunnel.crawl.table_max | n) of \(.tunnel.crawl.table_limit | n)",
  "  bitmagnet: \(.crawler.torrents_hour | n) torrents an hour, \(.crawler.cores | n) processors, \(.crawler.dht_questions_s | n) DHT questions a second, queue up to \(.crawler.queue_max | n)",
  "  index: \((.index.bytes // 0) / 1048576 | floor) MB, \(.index.torrents | n) torrents, \(.index.bytes_per_torrent | n) bytes a torrent, grows \(((.index.bytes_day // 0) / 1048576) | floor) MB a day, \(.index.days_per_generation | n) days a generation, archive share \(.index.archive_share | n)"' <<<"$found" 2>/dev/null || true
quality=$(kcurl "$base/quality?hours=$((days * 24))" 2>/dev/null) || quality=''
if [[ -n $quality ]]; then
  echo "== the quality of the index (checked / with a seed / share)"
  jq -r '
    def row(t): "  \(t): \(.n) / \(.hits) / \(if .share == null then "?" else (.share * 100 | floor | tostring) + " %" end)";
    "  verdicts: \(.health.checked) of about \(.torrents) torrents, \(.health.dead) dead ends, \(.health.due) due",
    (.audit | row("drawn by chance")), (.claim.claimed | row("the index claims seeders")),
    (.claim.unclaimed | row("the index claims none")),
    (.decay[] | row("a verdict seeded, again after " + .bucket)),
    "  a check: \(.cost.took_ms) ms, \(.cost.peers_per_check // "?") peers named, \(((.cost.answered_share // 0) * 100) | floor) % of calls answered, \(((.cost.refused_share // 0) * 100) | floor) % hung up"' <<<"$quality"
fi
