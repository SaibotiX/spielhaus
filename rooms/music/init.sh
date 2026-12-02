#!/usr/bin/env bash
# rooms/music/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory and the music library folder
# (Lidarr refuses a root folder that does not exist). Lidarr needs no seed
# file: every start-time setting comes from LIDARR__ variables in compose.yaml.
# No chown: the server's account owns what it makes (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

mkdir -p data/music data/library/music
