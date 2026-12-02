#!/usr/bin/env bash
# rooms/swarm/tick.sh — the room's part on the host, run every two minutes by
# the house's heal timer (bin/spielhaus heal), as the server's account,
# whatever the room's containers do.
#
# It writes down what EVERY container of the house takes right now (memory,
# processor time, disk traffic, processes, how long each stood still waiting
# for memory, processor and disk): one line in data/swarm.host/. A container
# sees the server as a whole and itself, never the other containers; only
# the host can tell who pays when the Swarm room takes more. The room mounts
# that folder read-only and its findings read it. Because the tick also
# runs while the crawl is held, the time before the crawl begins is on
# record too.
#
# And it tells the operator (the notify room, through `bin/spielhaus notify`)
# what happened to the room: the breaker opened or closed, a generation was
# archived or deleted. The sentence is made here from the event's kind and
# its numbers alone (tools/hostsample.py); nothing a container wrote is
# passed on as text.
#
# Reads no secret and prints nothing. Before the room's first `up` there is
# no data/swarm.host, and the tick does nothing.
set -euo pipefail
cd "$(dirname "$0")/../.."
out=data/swarm.host
[[ -d $out && ! -L $out ]] || exit 0
command -v python3 >/dev/null 2>&1 || exit 1
while IFS=$'\t' read -r tag title message; do
  if [[ $tag == NOTIFY && -n $title ]]; then bin/spielhaus notify "$title" "$message" >/dev/null 2>&1 || true; fi
done < <(python3 -I -S -B rooms/swarm/tools/hostsample.py "$out" data/swarm/events.jsonl)
