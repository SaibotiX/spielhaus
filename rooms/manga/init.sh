#!/usr/bin/env bash
# rooms/manga/init.sh — runs before every `up` and `wake`, as the server's
# account. Idempotent: creates the directories the room's compose file binds,
# so Docker never creates one as root: Suwayomi's data directory, the mount
# point of the downloads folder inside it (a nested bind mount), the mount
# point of the tmpfs over bin/ (see compose.yaml) and the manga
# library with its mangas/ folder, which the read room shows, and the
# butler's folders data/butler and data/butler/manga (mode 700: the relay's
# socket file manga.sock, shared with the butler, never with Suwayomi).
# Renders nothing: Suwayomi writes data/manga/server.conf itself from its
# reference config when the file is missing and keeps the operator's settings
# there, so this script never creates, renders or deletes it. The store list
# is set by wire.sh through the API.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

[[ -n ${MANGA_USER:-} ]] || { echo "FAIL manga MANGA_USER is empty (run bin/spielhaus secrets init)" >&2; exit 1; }
[[ -n ${MANGA_PASSWORD:-} ]] || { echo "FAIL manga MANGA_PASSWORD is empty (run bin/spielhaus secrets init)" >&2; exit 1; }

# data/ is written by the containers: a symlink where a directory belongs is
# refused, never followed (the room contract).
for d in data/manga data/manga/downloads data/manga/bin data/library/manga data/library/manga/mangas; do
  [[ ! -L $d ]] || { echo "FAIL manga $d is a symlink: remove it and run up again" >&2; exit 1; }
done
# data/manga/bin is the mount point of the tmpfs in compose.yaml (the image's
# disabled browser engine, see compose.yaml); created here so Docker never
# creates it as root.
mkdir -p data/manga/downloads data/manga/bin data/library/manga/mangas

# The relay's folder (compose.yaml: manga-relay), the same symlink rule; the
# butler's and the AI room's init.sh make data/butler too.
for d in data/butler data/butler/manga; do
  [[ ! -L $d ]] || { echo "FAIL manga $d is a symlink: remove it and run up again" >&2; exit 1; }
  [[ ! -e $d || -d $d ]] || { echo "FAIL manga $d is not a directory: remove it and run up again" >&2; exit 1; }
  mkdir -p "$d"
  chmod 700 "$d"
done
