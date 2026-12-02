#!/usr/bin/env bash
# rooms/world/tools/handin.sh — run on a local machine: hands something in
# to the World room on the server. The room has no way out and nothing in the
# house fetches for it, so what it reads Japanese with comes from your
# workstation:
#
#   handin.sh language <folder>   the three language files of the Yomu
#                                 plugin (its data folder, as its build
#                                 scripts make it): ipadic.dat,
#                                 jmdict-pos.dat, word-levels.dat. Their
#                                 SHA-256 must equal the pins in
#                                 rooms/world/room.json ("language"); any
#                                 other file is refused here already.
#   handin.sh dict <folder>       StarDict dictionaries: one dictionary's
#                                 folder (it holds an .ifo file), or a folder
#                                 of such folders (each is handed in). One of
#                                 the same name is replaced. The room needs
#                                 JMdict; the name dictionaries (JMnedict)
#                                 let it tell names from words.
#   handin.sh list                what the server holds: names of
#                                 dictionaries, counts, sizes
#
# Everything lands in data/world.hand on the server, a folder the room's
# container can only read. Afterwards run `bin/spielhaus up world` on the
# server: its init.sh checks the language files' hashes again, puts them in
# place and restarts the room, which opens what was handed in once, at its
# first sentence.
#
# It talks to the server only through the ssh host SPIELHAUS_SSH (default:
# the alias `spielhaus`), copies with rsync, and prints names it was given,
# counts and sizes. SPIELHAUS_LIVE_REMOTE names the checkout on the server,
# relative to the server account's home (default: spielhaus/live). A name
# may hold letters, digits and . _ + - only (it becomes part of a command on
# the server). `dict` replaces a folder on the server and so deletes under
# data/: run it only when that is what you want.
# shellcheck disable=SC2029  # the commands for the server are built here on purpose, from checked names only
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
remote=${SPIELHAUS_SSH:-spielhaus}          # the ssh host (an alias in ~/.ssh/config) of the server
live=${SPIELHAUS_LIVE_REMOTE:-spielhaus/live}  # the checkout on the server, from the account's home
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=15)
names=(ipadic.dat jmdict-pos.dat word-levels.dat)
die() { echo "handin: $*" >&2; exit 1; }
usage() { sed -n '2,27p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }
# it becomes part of a command on the server
[[ $live =~ ^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$ && ! $live =~ (^|/)[.][.]?(/|$) ]] \
  || die "SPIELHAUS_LIVE_REMOTE must be a path below the server account's home (letters, digits and . _ - between slashes)"
hand="$live/data/world.hand"
# on_server <script>: run it there; answers with its exit code
on_server() { ssh "${ssh_opts[@]}" "$remote" "$1"; }
safe_name() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._+-]{0,99}$ ]]; }
# The folder on the server must be a real folder: nothing is written through a link.
check_place() {                               # check_place <language|dict>
  on_server "set -e; for d in '$hand' '$hand/$1'; do [ -d \"\$d\" ] && [ ! -L \"\$d\" ] || { echo \"handin: \$d is missing or a link on the server (run bin/spielhaus up world once: its init.sh makes the folders)\"; exit 1; }; done" \
    || die "the server's hand-in folder is not ready"
}

what=${1:-}
case $what in
  language)
    folder=${2:-}; folder=${folder%/}; [[ -d $folder ]] || usage
    command -v jq >/dev/null || die "jq is missing on this machine"
    for name in "${names[@]}"; do
      want=$(jq -r --arg n "$name" '.language[$n] // ""' "$room/room.json")
      [[ -n $want ]] || die "room.json pins no SHA-256 for $name yet: put the one of your build there first (sha256sum $name), on this machine and in the server's checkout (rooms/world/README.md, First start)"
      [[ $want =~ ^[0-9a-f]{64}$ ]] || die "room.json language.$name must be 64 lowercase hex characters"
      [[ -f $folder/$name ]] || die "$name is not in that folder"
      [[ $(sha256sum -- "$folder/$name" | cut -d' ' -f1) == "$want" ]] \
        || die "$name is not the pinned file: its SHA-256 differs from room.json (language). To use another build of it, change the pin first, in a commit, and try the room on a local machine (tools/trial.py)"
    done
    check_place language
    for name in "${names[@]}"; do
      rsync -tL --chmod=F644 -e "ssh ${ssh_opts[*]}" "$folder/$name" "$remote:$hand/language/$name" \
        || die "rsync failed for $name"
      want=$(jq -r --arg n "$name" '.language[$n]' "$room/room.json")
      there=$(ssh "${ssh_opts[@]}" "$remote" "sha256sum '$hand/language/$name' | cut -d' ' -f1" 2>/dev/null || true)
      [[ $there == "$want" ]] || die "the copy of $name on the server differs from the pin: hand it in again"
    done
    echo "handin: the three language files are on the server with the pinned hashes. Now, on the server: bin/spielhaus up world"
    ;;
  dict)
    folder=${2:-}; folder=${folder%/}; [[ -d $folder ]] || usage
    check_place dict
    list=()
    if compgen -G "$folder/*.ifo" >/dev/null; then
      list=("$folder")
    else
      for d in "$folder"/*/; do
        d=${d%/}
        compgen -G "$d/*.ifo" >/dev/null && list+=("$d")
      done
    fi
    ((${#list[@]})) || die "no StarDict dictionary found: neither $folder nor a folder inside it holds an .ifo file"
    for d in "${list[@]}"; do
      name=$(basename "$(cd "$d" && pwd -P)")
      safe_name "$name" || die "the dictionary folder '$name' must be named with letters, digits and . _ + - only: rename it and run again"
      on_server "set -e; t='$hand/dict/$name'; if [ -L \"\$t\" ]; then echo 'handin: the target is a link on the server'; exit 1; fi; mkdir -p \"\$t\"" \
        || die "the target folder could not be made on the server"
      rsync -rtL --delete --chmod=D755,F644 --exclude='.git' \
        -e "ssh ${ssh_opts[*]}" "$d/" "$remote:$hand/dict/$name/" \
        || die "rsync failed for $name"
      on_server "cd '$hand/dict/$name' && echo \"handin: dict/$name on the server: \$(find . -type f | wc -l) file(s), \$(du -sh . | cut -f1)\""
    done
    echo "handin: ${#list[@]} dictionary folder(s) handed in. Now, on the server: bin/spielhaus up world (it restarts the room, which then reads with them)"
    ;;
  list)
    # shellcheck disable=SC2016  # the script runs on the server
    on_server 'cd "$HOME/'"$hand"'" 2>/dev/null || { echo "handin: no hand-in folder on the server yet (bin/spielhaus up world makes it)"; exit 0; }
      for d in language dict; do
        [ -d "$d" ] || continue
        echo "$d: $(find "$d" -mindepth 1 -maxdepth 1 | wc -l) ($(du -sh "$d" | cut -f1)): $(find "$d" -mindepth 1 -maxdepth 1 -printf "%f " 2>/dev/null)"
      done'
    ;;
  *) usage;;
esac
