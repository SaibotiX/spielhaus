#!/usr/bin/env bash
# rooms/tube/tick.sh — the room's part on the machine, run with every heal
# (every two minutes) by the server's command, as the server's account: the
# look at the main tunnel's exit.
#
# YouTube refuses some VPN exits. While somebody is in the room, the house
# hops the main tunnel to another relay when the room's probe saw a refusal,
# and asks live every RELAY_ROTATE_MINUTES; an exit that passes is kept. A hop
# cuts every room of the tunnel for some seconds, so nothing here runs while
# the room is empty: no probe of YouTube, no hop.
#
# The work itself is `bin/spielhaus relay rotate`, the house's own verb. A
# round of hops can take minutes, so this room's room.json asks heal for more
# than the usual half minute (tick_seconds). Prints nothing.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
bash rooms/tube/probe.sh --present >/dev/null 2>&1 || exit 0
exec bin/spielhaus relay rotate
