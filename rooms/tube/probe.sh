#!/usr/bin/env bash
# rooms/tube/probe.sh — does YouTube accept the tunnel's current exit? The
# relay verb asks this after every hop, and the heal timer only while
# somebody is in the room (--present).
#   probe.sh --present       is somebody inside the room? An open MeTube page
#                            holds a connection from the door to port 8081
#                            (its live updates); the namespace's socket table
#                            is read as a count only and no site is touched.
#                            PASS = somebody is in. The door keeps an idle
#                            connection for about two minutes after a visit.
#   probe.sh                 one simulate-only yt-dlp run from the room's own
#                            container of a fixed public video (an animated
#                            short film); nothing is downloaded. PASS, or FAIL
#                            with the reason.
#   probe.sh --since <epoch> has the room seen YouTube's refusal since that
#                            time? Reads the container's log as counts only and
#                            touches no site. PASS = no refusal.
#   probe.sh --recover       the live probe; when it passes, the downloads that
#                            failed on the bot wall or on a rate limit are
#                            queued again through MeTube's retry (by URL),
#                            each failure once, at most 15 per run; the heal
#                            timer repeats the run.
# Prints PASS/FAIL lines only: no titles, no addresses. The user's own
# content is read (MeTube's history) but never printed.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
video='https://www.youtube.com/watch?v=aqz-KE-bpKQ'   # the official upload of an openly licensed animated short film
service="http://127.0.0.1:8083/tube"
wall='Sign in to confirm|not a bot|HTTP Error 429|Too Many Requests'   # what a refused exit looks like in yt-dlp's words
pass() { echo "PASS tube $1"; }
failed() { echo "FAIL tube $1: $2"; }

# --present: established connections to MeTube's port (8081 = 1F91) whose peer is not the loopback (the
# healthcheck's own curl), IPv4 and IPv6 table alike; a stopped container counts as empty
if [[ ${1:-} == --present ]]; then
  n=$(docker exec spielhaus-tube cat /proc/net/tcp /proc/net/tcp6 2>/dev/null \
        | awk '$4 == "01" && $2 ~ /:1F91$/ && $3 !~ /^(0100007F|0000000000000000FFFF00000100007F|00000000000000000000000001000000):/ {n++} END {print n + 0}' || true)
  if [[ ${n:-0} =~ ^[1-9][0-9]*$ ]]; then pass "somebody is in the room ($n open connection(s) from the door)"; exit 0; fi
  failed "present" "nobody is in the room"; exit 1
fi

# --since <epoch>: the log as counts (never lines: it names titles)
if [[ ${1:-} == --since ]]; then
  since=${2:-0}
  [[ $since =~ ^[0-9]+$ ]] || { failed "probe --since" "not a number"; exit 1; }
  args=(); (( since > 0 )) && args=(--since "$since")
  n=$(docker logs "${args[@]+"${args[@]}"}" spielhaus-tube 2>&1 | grep -ciE "$wall" || true)
  if [[ $n == 0 ]]; then pass "no refusal by YouTube since the last hop"; exit 0; fi
  failed "YouTube refused the exit since the last hop" "$n log line(s)"; exit 1
fi

# The live probe, as the room's own user, without touching the container's cache or config.
out=$(docker exec -u "$PUID:$PGID" spielhaus-tube yt-dlp -q --simulate --no-warnings --no-cache-dir --ignore-config \
        --sleep-requests 1 --print 'ok %(duration)s' "$video" 2>&1 || true)
rc=1
if grep -qE '^ok [0-9]+$' <<<"$out"; then
  pass "YouTube accepts the tunnel's exit (the test video answers, nothing downloaded)"; rc=0
elif grep -qiE "$wall" <<<"$out"; then
  failed "YouTube refuses the tunnel's exit" "the bot wall or a rate limit (bin/spielhaus relay hop)"
else
  why=$(grep -oE 'ERROR:.{0,80}' <<<"$out" | head -1 | sed -E 's/[A-Za-z0-9_-]{11}: /<id>: /' || true)
  failed "the test video" "yt-dlp: ${why:-no answer from the container}"
fi

# --recover: queue again what failed because of the old exit. MeTube's retry
# takes the done entry's URL as id and re-extracts, so each call takes seconds:
# at most 15 per run; a URL already queued or pending is skipped (the error
# entry stays in the Completed list until the new attempt replaces it).
#
# Every failure is queued again ONCE. A try that is cancelled leaves the old
# error entry in the Completed list as it was, and without a memory the next
# run, two minutes later, would queue it again and again: a download the user
# cancelled would keep coming back, even days after it failed. So what was
# queued again is remembered in
# .generated/counters/tube-recovered, one line per failure: a hash of the
# entry's address and of the time MeTube gave it, never the address itself. A
# try that fails anew on the wall is a new entry with a new time, so it gets
# its own one try. Lines whose entry has left the Completed list are dropped.
if [[ ${1:-} == --recover && $rc == 0 ]]; then
  seen=.generated/counters/tube-recovered
  hist=$(curl -s -m 20 "$service/history" || true)
  # one row per entry that failed on the wall: is it in the line already (0|1), its time, its address
  rows=$(jq -r --arg w "$wall" '
      ([.queue[]?, .pending[]?] | map(.url)) as $busy
      | .done[]? | select(.status == "error")
      | select(((.msg // "") + " " + (.error // "")) | test($w; "i"))
      | [(if (.url as $u | $busy | index($u)) then 1 else 0 end), (.timestamp // 0), .url] | @tsv' <<<"$hist" 2>/dev/null || true)
  k=0; n=0; before=0; keep=''
  while IFS=$'\t' read -r busy ts u; do
    [[ -n $u ]] || continue
    key=$(printf '%s %s' "$ts" "$u" | sha256sum | cut -c1-32)
    if grep -qxF "$key" "$seen" 2>/dev/null; then                 # queued again once before: left alone
      keep+="$key"$'\n'; [[ $busy == 1 ]] || before=$((before + 1)); continue
    fi
    [[ $busy == 0 ]] || continue
    (( k < 15 )) || continue
    k=$((k + 1)); crc=0
    ans=$(curl -s -m 90 -X POST -H 'Content-Type: application/json' --data "$(jq -cn --arg id "$u" '{id: $id}')" "$service/retry") || crc=$?
    st=$(jq -r '.status // ""' <<<"$ans" 2>/dev/null || true)
    [[ $st == ok ]] && n=$((n + 1))
    # remembered when MeTube answered, and when it was still busy with it after 90 s (curl's 28): it had its try
    if [[ $crc == 0 || $crc == 28 ]]; then keep+="$key"$'\n'; fi
  done <<<"$rows"
  # the memory is written anew only when MeTube's list was read: an empty answer must not empty it
  if jq -e '.done' <<<"$hist" >/dev/null 2>&1; then printf '%s' "$keep" > "$seen" 2>/dev/null || true; fi
  more=''; (( before > 0 )) && more="; $before left alone (queued again once before)"
  pass "recover: $n of $k download(s) that failed on the wall queued again$more"
fi
exit $rc
