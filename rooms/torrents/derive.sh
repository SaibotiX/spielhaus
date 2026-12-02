#!/usr/bin/env bash
# rooms/torrents/derive.sh — a value of .env that is computed from another:
# TORRENTS_PASSWORD_PBKDF2, the form in which qBittorrent's own settings file
# holds the password (PBKDF2, SHA-512, 100000 rounds, a fresh salt each time).
# The server's command runs it after `secrets init` and `secrets rotate`,
# with the file to change as its one argument, as the server's account.
#
# It rewrites that one line and nothing else, into a temporary file beside
# the target that is then moved. The password travels in the environment of
# one python3 process, never in an argument, and nothing is printed. The
# seed file is rendered from this value only once (init.sh), so a new salt
# for the same password changes nothing in the running room.
set -euo pipefail
f=${1:-}
[[ -n $f && -f $f && ! -L $f ]] || { echo "derive.sh: the file to change is missing" >&2; exit 2; }
pw=$(grep -E '^TORRENTS_PASSWORD=' "$f" | tail -n 1 | cut -d= -f2- || true)
[[ -n $pw ]] || exit 0
grep -qE '^TORRENTS_PASSWORD_PBKDF2=' "$f" || exit 0
pbkdf2=$(PW="$pw" python3 -c 'import os,hashlib,base64; s=os.urandom(16); k=hashlib.pbkdf2_hmac("sha512", os.environ["PW"].encode(), s, 100000, 64); print(base64.b64encode(s).decode()+":"+base64.b64encode(k).decode())')
tmp=$(mktemp -p "$(dirname "$f")" .env.XXXXXX); chmod 600 "$tmp"
V="$pbkdf2" awk 'BEGIN{FS=OFS="="; v=ENVIRON["V"]} $1=="TORRENTS_PASSWORD_PBKDF2"{print $1 "=" v; next} {print}' "$f" > "$tmp"
mv -f "$tmp" "$f"
