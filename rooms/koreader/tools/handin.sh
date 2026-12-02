#!/usr/bin/env bash
# rooms/koreader/tools/handin.sh — run on your workstation: hands something
# in to the KOReader room on the server. The room's program fetches nothing
# (its way out, the VPN tunnel, is for KOReader's own lookups) and nothing in
# the house fetches for it, so what it runs comes from your workstation:
#
#   handin.sh app <archive.tar.xz>     KOReader's official Linux build. Its
#                                      SHA-256 must equal the pin in
#                                      rooms/koreader/room.json ("app"); any
#                                      other file is refused here already.
#   handin.sh plugin <folder.koplugin> a plugin (the Yomu plugin: the folder
#                                      yomu.koplugin of reader-for-japanese). A
#                                      plugin of the same name on the server
#                                      is replaced: what is no longer in the
#                                      folder is removed there.
#   handin.sh dict <folder>            StarDict dictionaries: one dictionary's
#                                      folder (it holds an .ifo file), or a
#                                      folder of such folders (each is handed
#                                      in). One of the same name is replaced.
#   handin.sh font <file or folder>    font files (.ttf, .otf, .ttc)
#   handin.sh list                     what the server holds: names of
#                                      plugins and dictionaries, counts, sizes
#
# Everything lands in data/koreader.hand on the server, a folder the room's
# container can only read: nothing that runs in the room can change what was
# handed in. After `app` run `bin/spielhaus up koreader` on the server
# (init.sh checks the hash again and unpacks). After the others restart
# KOReader from the room's menu (⋯, Restart KOReader), or run
# `bash rooms/koreader/tools/reader.sh restart` on the server.
#
# It talks to the server only through the ssh host SPIELHAUS_SSH (default:
# the alias `spielhaus`), copies with rsync, and prints names it was given,
# counts and sizes. SPIELHAUS_LIVE_REMOTE names the checkout on the server,
# relative to the server account's home (default: spielhaus/live). A name
# may hold letters, digits and . _ + - only (it becomes part of a command on
# the server). `plugin` and `dict` replace a folder on the server and so
# delete under data/.
# shellcheck disable=SC2029  # the commands for the server are built here on purpose, from checked names only
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
remote=${SPIELHAUS_SSH:-spielhaus}          # the ssh host (an alias in ~/.ssh/config) of the server
live=${SPIELHAUS_LIVE_REMOTE:-spielhaus/live}  # the checkout on the server, from the account's home
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=15)
die() { echo "handin: $*" >&2; exit 1; }
usage() { sed -n '2,29p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }
# it becomes part of a command on the server
[[ $live =~ ^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$ && ! $live =~ (^|/)[.][.]?(/|$) ]] \
  || die "SPIELHAUS_LIVE_REMOTE must be a path below the server account's home (letters, digits and . _ - between slashes)"
hand="$live/data/koreader.hand"
# on_server <script>: run it there; its exit code is returned
on_server() { ssh "${ssh_opts[@]}" "$remote" "$1"; }
safe_name() { [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._+-]{0,99}$ ]]; }
# The folders on the server must be real folders: nothing is written through a link.
check_place() {                               # check_place <subfolder of the hand folder, or ''>
  on_server "set -e; for d in '$hand' '$hand${1:+/$1}'; do [ -d \"\$d\" ] && [ ! -L \"\$d\" ] || { echo \"handin: \$d is missing or a link on the server (run bin/spielhaus up koreader once: init.sh makes it)\"; exit 1; }; done" \
    || die "the server's hand-in folder is not ready"
}
# send_folder <local folder> <subfolder> <name>: the folder's files, links followed, as plain files
send_folder() {
  local src=$1 sub=$2 name=$3
  on_server "set -e; t='$hand/$sub/$name'; if [ -L \"\$t\" ]; then echo 'handin: the target is a link on the server'; exit 1; fi; mkdir -p \"\$t\"" \
    || die "the target folder could not be made on the server"
  rsync -rtL --delete --chmod=D755,F644 --exclude='.git' \
    -e "ssh ${ssh_opts[*]}" "$src/" "$remote:$hand/$sub/$name/" || die "rsync failed for $name"
  on_server "cd '$hand/$sub/$name' && echo \"handin: $sub/$name on the server: \$(find . -type f | wc -l) file(s), \$(du -sh . | cut -f1)\""
}

what=${1:-}
case $what in
  app)
    archive=${2:-}; [[ -f $archive ]] || usage
    command -v jq >/dev/null || die "jq is missing on this machine"
    version=$(jq -r '.app.version // ""' "$room/room.json")
    want=$(jq -r '.app.sha256 // ""' "$room/room.json")
    safe_name "$version" || die "room.json app.version is missing or has other characters than letters, digits and . _ + -"
    [[ $want =~ ^[0-9a-f]{64}$ ]] || die "room.json app.sha256 must be 64 lowercase hex characters"
    have=$(sha256sum -- "$archive" | cut -d' ' -f1)
    [[ $have == "$want" ]] || die "this file is not the pinned build: its SHA-256 differs from room.json (app.sha256). To run another build, change app.version and app.sha256 in room.json first."
    check_place ''
    name="koreader-$version.tar.xz"
    rsync -tL --chmod=F644 -e "ssh ${ssh_opts[*]}" "$archive" "$remote:$hand/$name" \
      || die "rsync failed for the archive"
    there=$(ssh "${ssh_opts[@]}" "$remote" "sha256sum '$hand/$name' | cut -d' ' -f1" 2>/dev/null || true)
    [[ $there == "$want" ]] || die "the copy on the server differs from the pin: hand it in again"
    echo "handin: KOReader $version is on the server and its SHA-256 is the pinned one. Now, on the server: bin/spielhaus up koreader"
    ;;
  plugin)
    folder=${2:-}; folder=${folder%/}; [[ -d $folder ]] || usage
    name=$(basename "$folder")
    if [[ $name != *.koplugin ]] || ! safe_name "$name"; then die "a plugin is a folder named <name>.koplugin (letters, digits and . _ + -)"; fi
    [[ -f $folder/main.lua && -f $folder/_meta.lua ]] || die "$name holds no main.lua and _meta.lua: not a KOReader plugin"
    check_place plugins
    send_folder "$folder" plugins "$name"
    echo "handin: now restart KOReader from the room's menu, or on the server: bash rooms/koreader/tools/reader.sh restart"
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
      send_folder "$d" dict "$name"
    done
    echo "handin: ${#list[@]} dictionary folder(s) handed in; restart KOReader from the room's menu (Yomu indexes new dictionaries at its next start)"
    ;;
  font)
    src=${2:-}; src=${src%/}; [[ -e $src ]] || usage
    check_place fonts
    if [[ -d $src ]]; then
      name=$(basename "$(cd "$src" && pwd -P)")
      safe_name "$name" || die "the font folder must be named with letters, digits and . _ + - only"
      send_folder "$src" fonts "$name"
    else
      name=$(basename "$src")
      if [[ ! ${name,,} =~ \.(ttf|otf|ttc)$ ]] || ! safe_name "$name"; then die "a font file ends in .ttf, .otf or .ttc and is named with letters, digits and . _ + - only"; fi
      rsync -tL --chmod=F644 -e "ssh ${ssh_opts[*]}" "$src" "$remote:$hand/fonts/$name" \
        || die "rsync failed for $name"
      echo "handin: fonts/$name is on the server"
    fi
    echo "handin: now restart KOReader from the room's menu; the fonts appear in its font list"
    ;;
  list)
    # shellcheck disable=SC2016  # the script runs on the server
    on_server 'cd "$HOME/'"$hand"'" 2>/dev/null || { echo "handin: no hand-in folder on the server yet (bin/spielhaus up koreader makes it)"; exit 0; }
      echo "archives: $(find . -maxdepth 1 -type f -name "*.tar.xz" | wc -l) ($(find . -maxdepth 1 -type f -name "*.tar.xz" -printf "%f " 2>/dev/null))"
      for d in plugins dict fonts; do
        [ -d "$d" ] || continue
        echo "$d: $(find "$d" -mindepth 1 -maxdepth 1 | wc -l) ($(du -sh "$d" | cut -f1)): $(find "$d" -mindepth 1 -maxdepth 1 -printf "%f " 2>/dev/null)"
      done'
    ;;
  *) usage;;
esac
