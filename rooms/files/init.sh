#!/usr/bin/env bash
# rooms/files/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory and the seven library
# subtrees copyparty exposes, then renders data/files/copyparty.conf from the
# seed on every run (the files login is applied at every start), replacing
# the file only when the content changed. When it changed,
# copyparty's saved login sessions are ended too (a rotated password must not
# leave the old browser session valid) and the running room is restarted.
# data/ is written by the containers, so every path in it is treated as
# hostile (the room contract).
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

[[ -n ${FILES_USER:-} && -n ${FILES_PASSWORD:-} ]] || { echo "FAIL files FILES_USER or FILES_PASSWORD is empty (run secrets init)" >&2; exit 1; }

# Every bind-mount source and every volume the config names (Docker, or
# copyparty, would otherwise meet a missing directory). No chown.
mkdir -p data/files/hists \
  data/library/movies data/library/tv data/library/music data/library/books \
  data/library/manga data/library/tube data/library/inbox

# Render into a temporary file next to the target (mode 600: it holds the
# password), then compare with a regular, non-symlink target and move it into
# place only if it differs. The temporary name does not end in .conf, so a
# running copyparty never loads a half-written file.
dst=data/files/copyparty.conf
if [[ -e $dst && ! -L $dst && ! -f $dst ]]; then
  echo "FAIL files $dst is not a regular file: remove it and run up again" >&2; exit 1
fi
tmp=$(mktemp -p data/files)
trap 'rm -f -- "$tmp"' EXIT
# shellcheck disable=SC2016  # the variable list is for envsubst, not the shell
envsubst '${FILES_USER} ${FILES_PASSWORD}' < rooms/files/seed/copyparty.conf > "$tmp"
if [[ -f $dst && ! -L $dst ]] && cmp -s -- "$tmp" "$dst"; then
  exit 0
fi
mv -T -- "$tmp" "$dst"
echo "files: rendered $dst"

# copyparty keeps one session key per account in data/files/copyparty/
# sessions.db across restarts and password changes, and accepts that key like
# the password. Removing the database (copyparty recreates it empty at its next
# start) signs every browser and drive out, so a rotated password really
# replaces the old one. A running copyparty keeps its old accounts and settings
# until it restarts: stop it, remove the sessions, start the existing
# container again (never a create). Never follow a symlink out of data/.
sessions=data/files/copyparty/sessions.db
running=$(docker ps -q --filter 'name=^spielhaus-files$' 2>/dev/null || true)
[[ -z $running ]] || docker stop -t 15 spielhaus-files >/dev/null
if [[ ! -L data/files/copyparty && ( -f $sessions || -L $sessions ) ]]; then
  rm -f -- "$sessions"
  echo "files: saved login sessions ended"
fi
if [[ -n $running ]]; then
  docker start spielhaus-files >/dev/null
  echo "files: configuration changed, room restarted"
fi
