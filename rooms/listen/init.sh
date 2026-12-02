#!/usr/bin/env bash
# rooms/listen/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the two directories the listen room binds (its state
# and the music library it reads) and refuses to start Navidrome without the
# encryption key, because the key must exist before the first start and is
# never changed afterwards. Nothing is seeded: Navidrome
# takes its whole configuration from the environment.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

[[ -n ${LISTEN_ENCRYPTION_KEY:-} ]] || { echo "FAIL listen LISTEN_ENCRYPTION_KEY is empty (run secrets init)" >&2; exit 1; }

# Every bind-mount source (Docker would create a missing one as root).
mkdir -p data/listen data/library/music
