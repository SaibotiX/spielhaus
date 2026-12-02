#!/usr/bin/env bash
# rooms/vlc/init.sh — runs before every `up`, as the server's account.
# Three things, in this order:
#   1. It refuses to start the room when a value it cannot run without is
#      empty (the room would restart forever), and makes the folders the
#      compose file binds: data/vlc (the room's state, mode 700) and
#      data/vlc.app (the unpacked VLC); and data/vlc.hand, where the operator
#      hands VLC's archive in (tools/handin.sh). Docker would create
#      a missing bind source as root. The four shelves of the library the
#      room mounts read-only must be there already.
#   2. VLC itself. room.json names the build the room runs ("app": version
#      and SHA-256 of the archive tools/bundle.sh made of Debian's
#      packages). When data/vlc.app does not hold that build yet, the
#      archive is looked for among the *.tar.xz files of data/vlc.hand: the
#      one whose SHA-256 equals the pin is unpacked beside the old build,
#      checked for the program and its plugins, and put in its place; then
#      data/vlc.app/PIN names it. An archive with another hash is never
#      unpacked. Without the archive the room starts all the same: it plays
#      what a browser plays by itself, and says that VLC was not handed in
#      yet. Nothing is fetched: the room has no way out, and the host never
#      fetches.
#   3. The code hash rule: it hashes rooms/vlc/app and rooms/vlc/www exactly
#      as the room does at start (app/core/codehash.py), adds the PIN,
#      compares the result with data/vlc/.code-sha, and when it differs
#      restarts the running container and records the new value. Why: `up`
#      recreates a container only when its compose configuration changed;
#      code and VLC are read-only mounts, so a change to either would
#      otherwise keep running the old one. (A restart ends the films that
#      VLC is converting at that moment; their pages go on from where they
#      stand, and a film that plays as it is does not notice.)
# data/ is written by containers, so every path in it is treated as hostile:
# nothing here goes through a symlink. Idempotent; reads no secret value
# except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/vlc
app=data/vlc.app
hand=data/vlc.hand
sha_file=$dir/.code-sha
new='' tmp=''                       # what an unfinished run leaves behind
cleanup() {
  [[ -z $new ]] || rm -rf -- "$new"
  [[ -z $tmp ]] || rm -f -- "$tmp"
}
trap cleanup EXIT
fail() { echo "FAIL vlc $*" >&2; exit 1; }
# real_dir <path>: make it when missing; refuse a link or anything that is no folder
real_dir() {
  [[ ! -L $1 ]] || fail "$1 is a symlink: remove it and run up again"
  [[ ! -e $1 || -d $1 ]] || fail "$1 is not a directory: remove it and run up again"
  mkdir -p "$1"
}
# plain_file <path>: 0 when it is a regular file and no link
plain_file() { [[ -f $1 && ! -L $1 ]]; }
# has_vlc <tree>: 0 when the folder holds VLC's program and its plugins
has_vlc() { [[ -x $1/usr/bin/vlc && ! -L $1/usr/bin/vlc ]] && compgen -G "$1/usr/lib/*/vlc/plugins/plugins.dat" >/dev/null; }
# links_stay_inside <tree>: takes out every link of the tree that leads out of
# it. Debian's packages hold a few that name the system's own folders (font
# settings under /usr/share); unpacked here they would point into the host's
# files. VLC needs none of them (the room writes its own font settings), and
# the house allows no link under data/ that leaves data/ (bin/spielhaus doctor).
links_stay_inside() {
  local root link gone=0
  root=$(realpath -e -- "$1") || fail "$1 cannot be resolved"
  while IFS= read -r -d '' link; do
    case $(realpath -m -- "$link") in
      "$root"/*) ;;
      *) rm -f -- "$link"; gone=$((gone + 1));;
    esac
  done < <(find "$1" -type l -print0)
  ((gone == 0)) || echo "vlc: took $gone link(s) out of the unpacked VLC that led out of its folder"
}

# 1. The values and the folders.
[[ -n ${VLC_PASSWORD:-} ]] || fail "VLC_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${VLC_API_KEY:-} ]] || fail "VLC_API_KEY is empty (run bin/spielhaus secrets init)"
for d in "$dir" "$app" "$hand"; do real_dir "$d"; done
chmod 700 "$dir" "$hand"
# The library's shelves the room mounts read-only: Docker would create a
# missing one as root inside the sealed library, so the room is not started
# without them (they are made by the operator: bin/spielhaus, SEALED).
for d in data/library/tv data/library/movies data/library/tube data/library/music; do
  [[ -d $d && ! -L $d ]] || fail "$d is missing or a symlink (a library section is made by the operator: sudo install -d -o ${PUID:-PUID} -g ${PGID:-PGID} $d)"
done

# 2. VLC: the build room.json pins, unpacked from the handed-in archive.
version=$(jq -r '.app.version // ""' rooms/vlc/room.json)
want=$(jq -r '.app.sha256 // ""' rooms/vlc/room.json)
[[ $version =~ ^[A-Za-z0-9][A-Za-z0-9._+~:-]{0,79}$ ]] || fail "room.json app.version is missing or has other characters than letters, digits and . _ + ~ : -"
[[ $want =~ ^[0-9a-f]{64}$ ]] || fail "room.json app.sha256 must be 64 lowercase hex characters"
pin_file=$app/PIN
tree=$app/tree
have=''
if plain_file "$pin_file"; then have=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
if [[ $have == "$version $want" && -d $tree && ! -L $tree ]] && has_vlc "$tree"; then
  links_stay_inside "$tree"           # the pinned build is there
else
  archive=''
  while IFS= read -r -d '' f; do
    plain_file "$f" || continue
    if [[ $(sha256sum -- "$f" | cut -d' ' -f1) == "$want" ]]; then archive=$f; break; fi
  done < <(find "$hand" -maxdepth 1 -type f -name '*.tar.xz' -print0 2>/dev/null)
  if [[ -z $archive ]]; then
    echo "vlc: note: VLC $version is not in $hand yet (no *.tar.xz there has the pinned SHA-256); hand it in from your workstation with rooms/vlc/tools/handin.sh <archive>, then run up again. Until then the room plays only what a browser plays by itself."
  else
    new=$app/tree.new
    old=$app/tree.old
    for d in "$new" "$old"; do
      [[ ! -L $d ]] || fail "$d is a symlink: remove it and run up again"
      rm -rf -- "$d"
    done
    mkdir "$new"
    # the archive is the pinned one (its hash was just compared); members keep
    # no owner, and tar itself refuses a name that leaves the folder
    tar -xJf "$archive" -C "$new" --no-same-owner --strip-components=1
    links_stay_inside "$new"
    has_vlc "$new" || fail "the archive with the pinned hash holds no usr/bin/vlc with its plugins: nothing was changed"
    [[ ! -L $tree ]] || fail "$tree is a symlink: remove it and run up again"
    rm -f -- "$pin_file"                # no PIN while the build is being changed
    if [[ -e $tree ]]; then mv -T -- "$tree" "$old"; fi
    mv -T -- "$new" "$tree"; new=''
    rm -rf -- "$old"
    tmp=$(mktemp -p "$app")
    printf '%s %s\n' "$version" "$want" > "$tmp"
    chmod 644 "$tmp"
    mv -T -- "$tmp" "$pin_file"; tmp=''
    echo "vlc: unpacked VLC $version ($(find "$tree" -type f | wc -l) files) from the handed-in archive"
  fi
fi

# 3. The code hash: the same command core/codehash.py documents, then the PIN.
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi
code=$(cd rooms/vlc && find app www -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/vlc could not be computed"
pin_now=''
if plain_file "$pin_file"; then pin_now=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
mark="$code ${pin_now:-no build}"

old_mark=''
if plain_file "$sha_file"; then old_mark=$(head -c 400 -- "$sha_file" | head -n 1 || true); fi
[[ $old_mark == "$mark" ]] && exit 0

# The code or the build changed: restart the running room so that it loads
# them (a restart ends no login: sessions live in room.db), then record it.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-vlc$' 2>/dev/null || true) ]]; then
  docker restart -t 15 spielhaus-vlc >/dev/null
  echo "vlc: restarted the room to load the changed code or build"
fi
tmp=$(mktemp -p "$dir")
printf '%s\n' "$mark" > "$tmp"
mv -T -- "$tmp" "$sha_file"; tmp=''
echo "vlc: recorded the code hash in $sha_file"
