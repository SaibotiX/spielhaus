#!/usr/bin/env bash
# rooms/torrents/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the download tree and the room's state directory,
# checks that the library's inbox is there (the category inbox saves into
# it) and renders qBittorrent's configuration once (only when the file is
# missing).
# data/ is written by the containers, so every path in it is treated as
# hostile (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# The inbox is a folder of the library, which is sealed (root's): the files
# room's start makes it, or the operator does. Docker would make a missing mount
# source as root, and a link there would hand the room another folder.
[[ -d data/library/inbox && ! -L data/library/inbox ]] || { echo "FAIL torrents data/library/inbox is missing or a link (the library's inbox, which the category inbox saves into): sudo install -d -o ${PUID:-PUID} -g ${PGID:-PGID} data/library/inbox" >&2; exit 1; }
mkdir -p data/torrents/qBittorrent \
  data/library/downloads/torrents/movies data/library/downloads/torrents/tv \
  data/library/downloads/torrents/music data/library/downloads/torrents/books \
  data/library/downloads/torrents/incomplete data/library/downloads/orphaned

seed() {                            # seed <template> <target> '<${VAR} ${VAR2}>'
  local src=$1 dst=$2 vars=$3 tmp
  [[ ! -e "$dst" && ! -L "$dst" ]] || return 0
  tmp=$(mktemp -p "$(dirname "$dst")")
  envsubst "$vars" < "$src" > "$tmp"
  mv -T "$tmp" "$dst"
  echo "torrents: seeded $dst"
}
[[ -n ${TORRENTS_PASSWORD_PBKDF2:-} ]] || { echo "FAIL torrents TORRENTS_PASSWORD_PBKDF2 is empty (run secrets init)" >&2; exit 1; }
# shellcheck disable=SC2016  # the variable list is for envsubst, not the shell
seed rooms/torrents/seed/qBittorrent.conf data/torrents/qBittorrent/qBittorrent.conf '${TORRENTS_USER} ${TORRENTS_PASSWORD_PBKDF2}'
