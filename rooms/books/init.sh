#!/usr/bin/env bash
# rooms/books/init.sh — runs before every `up`, as the server's account.
# Idempotent: checks the room's .env values and creates the directories the
# compose file binds or Bindery needs at start: its state directory, the
# books library (its root folder) and the download area
# (BINDERY_DOWNLOAD_DIR, validated at start). Bindery needs no seed
# file: everything it must know before its first start comes from the
# environment in compose.yaml. data/ is written by the containers, so nothing
# here reads from it (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# Without the key from .env Bindery would invent its own on the first start
# and keep it, and nothing could reach its API. Bindery refuses passwords
# shorter than 8 characters (secrets init generates 24).
for v in BOOKS_USER BOOKS_PASSWORD BOOKS_API_KEY; do
  [[ -n ${!v:-} ]] || { echo "FAIL books $v is empty in .env (run bin/spielhaus secrets init)" >&2; exit 1; }
done
(( ${#BOOKS_PASSWORD} >= 8 )) || { echo "FAIL books BOOKS_PASSWORD is shorter than 8 characters (Bindery refuses it)" >&2; exit 1; }

# Every bind-mount source and the two folders Bindery checks at start.
# No chown: the server's account owns what it makes (PUID:PGID).
mkdir -p data/books data/library/books data/library/downloads
