#!/usr/bin/env bash
# rooms/series/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory and the parts of the library
# Sonarr works in (its root folder and the two tv download folders), because
# Docker would create a missing bind source as root. Sonarr needs no seed
# file: its base path, API key, login mode and analytics switch come from the
# SONARR__ variables in compose.yaml, the rest is set by wire.sh.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root

mkdir -p data/series \
  data/library/tv \
  data/library/downloads/torrents/tv \
  data/library/downloads/usenet/tv
