#!/usr/bin/env bash
# rooms/anki/tools/handin.sh — run on your workstation: hands Anki itself in
# to the Anki room on the server. The room's program fetches nothing (its
# way out, the VPN tunnel, is for Anki's own sync) and nothing in the house
# fetches for it, so what it runs comes from your workstation:
#
#   handin.sh <archive.tar.zst>   Anki's official Linux build
#                                 (anki-<version>-linux-x86_64.tar.zst from
#                                 Anki's release page). Its SHA-256 must
#                                 equal the pin in rooms/anki/room.json
#                                 ("app"); any other file is refused here
#                                 already.
#   handin.sh list                which archives the server holds, and which
#                                 build is unpacked
#
# The archive lands in data/anki.hand on the server, a folder the room's
# container does not get at all. Then run `bin/spielhaus up anki` on the
# server: init.sh checks the hash again and unpacks what the room runs into
# data/anki.app, which the container can only read.
#
# It talks to the server only through the ssh host SPIELHAUS_SSH (default:
# the alias `spielhaus`), copies with rsync, and prints counts and the
# version from room.json. SPIELHAUS_LIVE_REMOTE names the checkout on the
# server, relative to the server account's home (default: spielhaus/live).
# shellcheck disable=SC2029  # the commands for the server are built here on purpose, from checked names only
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
remote=${SPIELHAUS_SSH:-spielhaus}          # the ssh host (an alias in ~/.ssh/config) of the server
live=${SPIELHAUS_LIVE_REMOTE:-spielhaus/live}  # the checkout on the server, from the account's home
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=15)
die() { echo "handin: $*" >&2; exit 1; }
usage() { sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }
# it becomes part of a command on the server
[[ $live =~ ^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$ && ! $live =~ (^|/)[.][.]?(/|$) ]] \
  || die "SPIELHAUS_LIVE_REMOTE must be a path below the server account's home (letters, digits and . _ - between slashes)"
hand="$live/data/anki.hand"
# on_server <script>: run it there and return its exit code
on_server() { ssh "${ssh_opts[@]}" "$remote" "$1"; }

what=${1:-}
case $what in
  ''|-h|--help) usage;;
  list)
    # shellcheck disable=SC2016  # the script runs on the server
    on_server 'cd "$HOME/'"$hand"'" 2>/dev/null || { echo "handin: no hand-in folder on the server yet (bin/spielhaus up anki makes it)"; exit 0; }
      echo "archives handed in: $(find . -maxdepth 1 -type f -name "*.tar.zst" | wc -l) ($(du -sh . | cut -f1))"
      pin="$HOME/'"$live"'/data/anki.app/PIN"
      if [ -f "$pin" ] && [ ! -L "$pin" ]; then echo "unpacked build: Anki $(head -c 80 "$pin" | cut -d" " -f1)"; else echo "unpacked build: none yet"; fi'
    ;;
  *)
    archive=$what; [[ -f $archive ]] || usage
    command -v jq >/dev/null || die "jq is missing on this machine"
    version=$(jq -r '.app.version // ""' "$room/room.json")
    want=$(jq -r '.app.sha256 // ""' "$room/room.json")
    [[ $version =~ ^[A-Za-z0-9][A-Za-z0-9._+-]{0,79}$ ]] || die "room.json app.version is missing or has other characters than letters, digits and . _ + -"
    [[ $want =~ ^[0-9a-f]{64}$ ]] || die "room.json app.sha256 must be 64 lowercase hex characters"
    have=$(sha256sum -- "$archive" | cut -d' ' -f1)
    [[ $have == "$want" ]] || die "this file is not the pinned build: its SHA-256 differs from room.json (app.sha256). To run another build, change app.version and app.sha256 in room.json first (README, 'A newer Anki')."
    on_server "set -e; d='$hand'; [ -d \"\$d\" ] && [ ! -L \"\$d\" ] || { echo \"handin: \$d is missing or a link on the server (run bin/spielhaus up anki once: init.sh makes it)\"; exit 1; }" \
      || die "the server's hand-in folder is not ready"
    name="anki-$version-linux-x86_64.tar.zst"
    rsync -tL --chmod=F600 -e "ssh ${ssh_opts[*]}" "$archive" "$remote:$hand/$name" \
      || die "rsync failed for the archive"
    there=$(ssh "${ssh_opts[@]}" "$remote" "sha256sum '$hand/$name' | cut -d' ' -f1" 2>/dev/null || true)
    [[ $there == "$want" ]] || die "the copy on the server differs from the pin: hand it in again"
    echo "handin: Anki $version is on the server and its SHA-256 is the pinned one. Now, on the server: bin/spielhaus up anki"
    ;;
esac
