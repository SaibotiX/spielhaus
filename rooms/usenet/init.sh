#!/usr/bin/env bash
# rooms/usenet/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the Usenet download tree, the manga library folder the
# manga category writes into and the room's state directory,
# checks that the library's inbox is there (the category inbox writes into
# it), and renders SABnzbd's configuration once (only when missing).
# data/ is written by the containers, so every path in it is treated as
# hostile (the room contract): a symlink where a directory belongs is
# refused, never followed.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a

for d in data/usenet data/library/downloads/usenet data/library/manga data/library/manga/mangas data/library/inbox; do
  [[ ! -L $d ]] || { echo "FAIL usenet $d is a symlink: remove it and run up again" >&2; exit 1; }
done
# The inbox is a folder of the library, which is sealed (root's): the files
# room's start makes it, or the operator does. Docker would make a missing mount
# source as root.
[[ -d data/library/inbox ]] || { echo "FAIL usenet data/library/inbox is missing (the library's inbox, which the category inbox saves into): sudo install -d -o ${PUID:-PUID} -g ${PGID:-PGID} data/library/inbox" >&2; exit 1; }
mkdir -p data/usenet \
  data/library/downloads/usenet/movies data/library/downloads/usenet/tv \
  data/library/downloads/usenet/music data/library/downloads/usenet/books \
  data/library/downloads/usenet/incomplete \
  data/library/manga/mangas

seed() {                            # seed <template> <target> '<${VAR} ${VAR2}>'
  local src=$1 dst=$2 vars=$3 tmp
  [[ ! -e "$dst" && ! -L "$dst" ]] || return 0
  tmp=$(mktemp -p "$(dirname "$dst")")
  envsubst "$vars" < "$src" > "$tmp"
  mv -T "$tmp" "$dst"
  echo "usenet: seeded $dst"
}
for v in USENET_USER USENET_PASSWORD USENET_API_KEY USENET_NZB_KEY SPIELHAUS_HOST; do
  [[ -n ${!v:-} ]] || { echo "FAIL usenet $v is empty (run secrets init)" >&2; exit 1; }
done
# shellcheck disable=SC2016  # the variable list is for envsubst, not the shell
seed rooms/usenet/seed/sabnzbd.ini data/usenet/sabnzbd.ini '${USENET_USER} ${USENET_PASSWORD} ${USENET_API_KEY} ${USENET_NZB_KEY} ${SPIELHAUS_HOST}'
