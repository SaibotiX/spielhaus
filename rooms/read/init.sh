#!/usr/bin/env bash
# rooms/read/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the directories the read room binds and renders
# Kavita's data/read/appsettings.json (the container's /config, which the
# linuxserver image links to Kavita's config directory) only when it is
# missing: a TokenKey generated here (it signs Kavita's login tokens; it
# never lives in .env), BaseUrl /read/, port 5000,
# listening on IPv4. The image copies its own default only when the file is
# missing, so this one wins. data/ is
# written by the container, so every path in it is treated as hostile
# (the room contract). No seed/ directory: the file is built by jq, and
# the key reaches it only through a pipe (never a command line).
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# Every bind-mount source (Docker would create a missing one as root), plus
# the manga library's download folder that Kavita's Manga library points at,
# so the library root exists before the first scan.
mkdir -p data/read data/library/books data/library/manga/mangas

# appsettings.json: render only when it neither exists nor is a symlink, into
# a temporary file next to it, then move it into place. To re-render it,
# delete it and run `bin/spielhaus up read` (every login token then expires).
f=data/read/appsettings.json
if [[ ! -e "$f" && ! -L "$f" ]]; then
  tmp=$(mktemp -p data/read)
  head -c 96 /dev/urandom | base64 -w0 \
    | jq -R '{TokenKey: ., Port: 5000, IpAddresses: "0.0.0.0", BaseUrl: "/read/", Cache: 75, AllowIFraming: false}' > "$tmp"
  mv -T "$tmp" "$f"
  echo "read: appsettings.json rendered"
fi
