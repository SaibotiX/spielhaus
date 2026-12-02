#!/usr/bin/env bash
# rooms/watch/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory, its cache directory beside
# it (data/watch.cache: a mount's source never lies inside a folder the
# container can write, see compose.yaml) and the two library subtrees it
# mounts, and copies Jellyfin's network.xml once (only when the file is
# missing). data/ is written by the containers, so every path in it is
# treated as hostile (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

mkdir -p data/watch/config data/watch.cache data/library/movies data/library/tv

# network.xml has no ${VARIABLES}: copied, not rendered. Only when the target
# neither exists nor is a symlink; via a temporary file next to it, then mv.
src=rooms/watch/seed/network.xml dst=data/watch/config/network.xml
if [[ ! -e "$dst" && ! -L "$dst" ]]; then
  tmp=$(mktemp -p data/watch/config)
  cat "$src" > "$tmp"
  chmod 644 "$tmp"                 # mktemp creates 0600; Jellyfin rewrites the file as PUID anyway
  mv -T "$tmp" "$dst"
  echo "watch: seeded $dst"
fi
