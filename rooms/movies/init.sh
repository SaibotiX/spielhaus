#!/usr/bin/env bash
# rooms/movies/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory and the movies library
# folder (Radarr's root folder must exist before wire.sh registers it).
# Radarr needs no seed file: everything it must know before its first start
# comes from the environment in compose.yaml. data/ is written by the
# containers, so nothing here reads from it (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# Without a key from .env Radarr would invent its own, and nothing could reach it.
for v in MOVIES_API_KEY MOVIES_USER MOVIES_PASSWORD; do
  [[ -n ${!v:-} ]] || { echo "FAIL movies $v is empty in .env (run bin/spielhaus secrets init)" >&2; exit 1; }
done

mkdir -p data/movies data/library/movies
