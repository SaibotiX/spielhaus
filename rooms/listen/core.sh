#!/usr/bin/env bash
# rooms/listen/core.sh — the room's own part in the leak tests (`test core`),
# run by the server's command as the server's account. Navidrome lets in
# whoever the hallway vouches for (the Remote-User header), so it must take
# that header from the hallway alone: a container on the house's plain
# network that sends the header itself is turned away. That is a fence of
# the house, so the proof belongs to the leak tests.
#
# Prints one PASS, FAIL or SKIP line. Reads no secret. The stages around a
# tunnel's stop (--before, --after) are not this room's.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1          # repository root
[[ -z ${1:-} ]] || exit 0
curl_image=curlimages/curl:8.22.0
if [[ $(docker inspect -f '{{.State.Running}}' spielhaus-listen 2>/dev/null) != true ]]; then echo "SKIP listen 15: the room is not running"; exit 0; fi
code=$(docker run --rm --network spielhaus-plain "$curl_image" -s -o /dev/null -w '%{http_code}' -m 10 -H 'Remote-User: spielhaus' http://listen:4533/listen/api/user 2>/dev/null || true)
if [[ $code == 401 ]]; then echo "PASS listen 15: listen refuses a forged Remote-User from a plain container"
else echo "FAIL listen 15: listen answered $code to a forged Remote-User"; fi
exit 0
