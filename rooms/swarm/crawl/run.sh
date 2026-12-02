#!/bin/sh
# rooms/swarm/crawl/run.sh — the crawler container's start: the valve's other
# end. It runs bitmagnet only while the room's keeper says so.
#
# The keeper writes one line into /ctl/crawl every few seconds:
# `run <unix time> <why>` or `hold <unix time> <why>` (app/keeper/valve.py).
# This script reads it every two seconds. bitmagnet runs while the line says
# `run` and is younger than 90 seconds; otherwise bitmagnet is ended and
# the script waits. So the keeper stops the crawl at once (the breaker, the
# end of a generation, the operator's button), and a keeper that is gone stops
# it within 90 seconds: nobody would watch the cap and the server then.
#
# bitmagnet runs with all three of its workers: the crawler, the classifier
# queue, and its small web server, which the compose file limits to the
# health page and the numbers (HTTP_SERVER_OPTIONS=health,prometheus).
# The film database (TMDB) is asked only with the operator's own key: without
# SWARM_TMDB_API_KEY the lookups are switched off, because bitmagnet would
# otherwise use a key it shares with every other installation, and send
# that database the titles it finds.
#
# `run.sh --check` is the second half of the container's health check: held
# is healthy; while bitmagnet is meant to run it must be alive and answer
# on its port. The script is the image's POSIX sh: no bash here.
set -u
ctl=${SWARM_CTL:-/ctl}/crawl
state=/tmp/swarm-crawl.state            # "held" or "run <pid>", for --check
child=''

wanted() {                              # 0 while the valve says run and is fresh
  [ -f "$ctl" ] || return 1
  word=''; stamp=''
  read -r word stamp _ < "$ctl" 2>/dev/null || true
  [ "$word" = run ] || return 1
  case $stamp in ''|*[!0-9]*) return 1;; esac
  age=$(( $(date +%s) - stamp ))
  [ "$age" -le 90 ] && [ "$age" -ge -10 ]
}

if [ "${1:-}" = --check ]; then
  read -r word pid < "$state" 2>/dev/null || exit 1
  [ "$word" = held ] && exit 0
  [ "$word" = run ] && kill -0 "$pid" 2>/dev/null || exit 1
  # any answer of its own web server counts; its health page says more, and the keeper reads that
  curl -s -o /dev/null -m 4 http://127.0.0.1:3333/status
  exit $?
fi

stop_child() {                          # end bitmagnet: ask, wait up to 30 s, then insist
  [ -n "$child" ] || return 0
  kill -TERM "$child" 2>/dev/null
  n=0
  while kill -0 "$child" 2>/dev/null && [ "$n" -lt 30 ]; do sleep 1; n=$((n + 1)); done
  kill -KILL "$child" 2>/dev/null
  wait "$child" 2>/dev/null
  child=''
}
trap 'stop_child; echo held > "$state"; exit 0' TERM INT

if [ -n "${TMDB_API_KEY:-}" ]; then
  export TMDB_ENABLED=true
else
  unset TMDB_API_KEY
  export TMDB_ENABLED=false
fi

echo held > "$state"
echo "swarm-crawl: waiting for the valve"
while :; do
  if wanted; then
    bitmagnet worker run --keys=http_server --keys=queue_server --keys=dht_crawler &
    child=$!
    echo "run $child" > "$state"
    echo "swarm-crawl: bitmagnet started"
    while kill -0 "$child" 2>/dev/null && wanted; do sleep 2; done
    if kill -0 "$child" 2>/dev/null; then
      echo "swarm-crawl: the valve says hold: ending bitmagnet"
    else
      echo "swarm-crawl: bitmagnet ended by itself"
    fi
    stop_child
    echo held > "$state"
    sleep 5                             # a bitmagnet that cannot start is not started in a tight loop
  else
    sleep 2
  fi
done
