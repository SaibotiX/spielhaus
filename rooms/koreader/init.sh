#!/usr/bin/env bash
# rooms/koreader/init.sh — runs before every `up`, as the server's account.
# Three things, in this order:
#   1. It refuses to start the room when a value it cannot run without is
#      empty (the room would restart forever), and makes the folders the
#      compose file binds: data/koreader (the room's state, mode 700),
#      data/koreader.app (the unpacked KOReader) and data/koreader.hand with
#      plugins/, dict/ and fonts/ (what the operator hands in with
#      tools/handin.sh). Docker would create a missing bind source as root.
#   2. KOReader itself. room.json names the build the room runs ("app":
#      version and SHA-256 of the official Linux archive). When
#      data/koreader.app does not hold that build yet, the archive is looked
#      for among the *.tar.xz files of data/koreader.hand: the one whose
#      SHA-256 equals the pin is unpacked beside the old build, checked for
#      KOReader's two start files, and put in its place; then
#      data/koreader.app/PIN names it. An archive with another hash is never
#      unpacked. Without the archive the room starts all the same and its
#      page says that KOReader was not handed in yet. Nothing is fetched:
#      the room's way out (the VPN tunnel) is for KOReader's own lookups,
#      the room's program fetches nothing, and the host never fetches.
#   3. The code hash rule: it hashes rooms/koreader/app and
#      rooms/koreader/www exactly as the room does at start (app/core/
#      codehash.py), adds the PIN, compares the result with
#      data/koreader/.code-sha, and when it differs restarts the running
#      container and records the new value. Why: `up` recreates a container
#      only when its compose configuration changed; code and KOReader are
#      read-only mounts, so a change to either would otherwise keep running
#      the old one. (A restart closes KOReader as its window would be
#      closed: the place in the book is saved.)
# data/ is written by containers, so every path in it is treated as hostile:
# nothing here goes through a symlink. Idempotent; reads no secret value
# except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/koreader
app=data/koreader.app
hand=data/koreader.hand
sha_file=$dir/.code-sha
fail() { echo "FAIL koreader $*" >&2; exit 1; }
# real_dir <path>: make it when missing; refuse a link or anything that is no folder
real_dir() {
  [[ ! -L $1 ]] || fail "$1 is a symlink: remove it and run up again"
  [[ ! -e $1 || -d $1 ]] || fail "$1 is not a directory: remove it and run up again"
  mkdir -p "$1"
}

# 1. The values and the folders.
[[ -n ${KOREADER_PASSWORD:-} ]] || fail "KOREADER_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${KOREADER_API_KEY:-} ]] || fail "KOREADER_API_KEY is empty (run bin/spielhaus secrets init)"
for d in "$dir" "$app" "$hand" "$hand/plugins" "$hand/dict" "$hand/fonts"; do real_dir "$d"; done
chmod 700 "$dir"
# The library sections the room mounts read-only: Docker would create a
# missing one as root inside the sealed library, so the room is not started
# without them (they are made by the operator: bin/spielhaus, SEALED).
for d in data/library/books data/library/manga; do
  [[ -d $d && ! -L $d ]] || fail "$d is missing or a symlink (a library section is made by the operator)"
done

# 2. KOReader: the build room.json pins, unpacked from the handed-in archive.
version=$(jq -r '.app.version // ""' rooms/koreader/room.json)
want=$(jq -r '.app.sha256 // ""' rooms/koreader/room.json)
[[ $version =~ ^[A-Za-z0-9._+-]{1,80}$ ]] || fail "room.json app.version is missing or has other characters than letters, digits and . _ + -"
[[ $want =~ ^[0-9a-f]{64}$ ]] || fail "room.json app.sha256 must be 64 lowercase hex characters"
pin_file=$app/PIN
tree=$app/tree
have=''
if [[ -f $pin_file && ! -L $pin_file ]]; then have=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
if [[ $have == "$version $want" && -d $tree && ! -L $tree && -f $tree/lib/koreader/reader.lua ]]; then
  :                                   # the pinned build is there
else
  archive=''
  while IFS= read -r -d '' f; do
    [[ -f $f && ! -L $f ]] || continue
    if [[ $(sha256sum -- "$f" | cut -d' ' -f1) == "$want" ]]; then archive=$f; break; fi
  done < <(find "$hand" -maxdepth 1 -type f -name '*.tar.xz' -print0 2>/dev/null)
  if [[ -z $archive ]]; then
    echo "koreader: note: KOReader $version is not in $hand yet (no *.tar.xz there has the pinned SHA-256); hand it in from your workstation with rooms/koreader/tools/handin.sh app <archive>, then run up again"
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
    tar -xJf "$archive" -C "$new" --no-same-owner
    [[ -f $new/lib/koreader/reader.lua && -x $new/lib/koreader/luajit ]] \
      || { rm -rf -- "$new"; fail "the archive with the pinned hash holds no lib/koreader/reader.lua and luajit: nothing was changed"; }
    [[ ! -L $tree ]] || fail "$tree is a symlink: remove it and run up again"
    rm -f -- "$pin_file"
    if [[ -e $tree ]]; then mv -T -- "$tree" "$old"; fi
    mv -T -- "$new" "$tree"
    rm -rf -- "$old"
    tmp=$(mktemp -p "$app")
    printf '%s %s\n' "$version" "$want" > "$tmp"
    chmod 644 "$tmp"
    mv -T -- "$tmp" "$pin_file"
    echo "koreader: unpacked KOReader $version ($(find "$tree" -type f | wc -l) files) from the handed-in archive"
  fi
fi

# 3. The code hash: the same command core/codehash.py documents, then the PIN.
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi
code=$(cd rooms/koreader && find app www -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/koreader could not be computed"
pin_now=''
if [[ -f $pin_file && ! -L $pin_file ]]; then pin_now=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
mark="$code ${pin_now:-no build}"

old_mark=''
if [[ -f $sha_file && ! -L $sha_file ]]; then
  old_mark=$(head -c 400 -- "$sha_file" | head -n 1 || true)
fi
[[ $old_mark == "$mark" ]] && exit 0

# The code or the build changed: restart the running room so that it loads
# them (a restart ends no login: sessions live in room.db), then record it.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-koreader$' 2>/dev/null || true) ]]; then
  docker restart -t 30 spielhaus-koreader >/dev/null
  echo "koreader: restarted the room to load the changed code or build"
fi
tmp=$(mktemp -p "$dir")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' "$mark" > "$tmp"
mv -T -- "$tmp" "$sha_file"
echo "koreader: recorded the code hash in $sha_file"
