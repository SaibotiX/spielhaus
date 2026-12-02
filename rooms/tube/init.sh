#!/usr/bin/env bash
# rooms/tube/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the directories this room binds (the video library,
# MeTube's state and the empty stand-in for the image's declared /downloads
# volume, see compose.yaml) and yt-dlp's temporary directory inside the library.
# There is no seed file: every MeTube setting is in compose.yaml.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# Docker would create a missing bind source as root; no chown needed, the
# server's account owns what it makes (MeTube's entrypoint chowns to PUID:PGID).
mkdir -p data/tube data/tube.downloads data/library/tube/.tmp
