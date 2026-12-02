#!/usr/bin/env bash
# rooms/anki/init.sh — runs before every `up`, as the server's account.
# Three things, in this order:
#   1. It refuses to start the room when a value it cannot run without is
#      empty (the room would restart forever), and makes the folders the
#      compose file binds: data/anki (the room's state, mode 700) and
#      data/anki.app (the unpacked Anki); and data/anki.hand, where the
#      operator hands Anki's archive in (README, "First start"). Docker would
#      create a missing bind source as root.
#   2. Anki itself. room.json names the build the room runs ("app": version
#      and SHA-256 of the official Linux archive, as Anki's release page
#      prints it). When data/anki.app does not hold that build yet, the
#      archive is looked for among the *.tar.zst files of data/anki.hand:
#      the one whose SHA-256 equals the pin is unpacked beside the old
#      build, checked for the two files the room starts, and put in its
#      place; then data/anki.app/PIN names it. An archive with another hash
#      is never unpacked. The archive also holds Anki's desktop window
#      (its window toolkit is about three quarters of the archive), which
#      the room never runs and which is left packed. Without the archive the room starts all the
#      same and its pages say that Anki was not handed in yet. Nothing is
#      fetched: the room's way out (the VPN tunnel) is for Anki's own sync,
#      the room's program fetches nothing, and the host never fetches.
#   3. The code hash rule: it hashes rooms/anki/app and rooms/anki/www
#      exactly as the room does at start (app/core/codehash.py), adds the
#      PIN, compares the result with data/anki/.code-sha, and when it
#      differs restarts the running container and records the new value.
#      Why: `up` recreates a container only when its compose configuration
#      changed; code and Anki are read-only mounts, so a change to either
#      would otherwise keep running the old one. (A restart closes the
#      collection as Anki closes it; a card that was open in a browser is
#      simply asked for again.)
# data/ is written by containers, so every path in it is treated as hostile:
# nothing here goes through a symlink. Idempotent; reads no secret value
# except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/anki
app=data/anki.app
hand=data/anki.hand
sha_file=$dir/.code-sha
new='' tmp=''                       # what an unfinished run leaves behind
cleanup() {
  [[ -z $new ]] || rm -rf -- "$new"
  [[ -z $tmp ]] || rm -f -- "$tmp"
}
trap cleanup EXIT
fail() { echo "FAIL anki $*" >&2; exit 1; }
# real_dir <path>: make it when missing; refuse a link or anything that is no folder
real_dir() {
  [[ ! -L $1 ]] || fail "$1 is a symlink: remove it and run up again"
  [[ ! -e $1 || -d $1 ]] || fail "$1 is not a directory: remove it and run up again"
  mkdir -p "$1"
}
# plain_file <path>: 0 when it is a regular file and no link
plain_file() { [[ -f $1 && ! -L $1 ]]; }

# 1. The values and the folders.
[[ -n ${ANKI_PASSWORD:-} ]] || fail "ANKI_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${ANKI_API_KEY:-} ]] || fail "ANKI_API_KEY is empty (run bin/spielhaus secrets init)"
for d in "$dir" "$app" "$hand"; do real_dir "$d"; done
chmod 700 "$dir" "$hand"

# 2. Anki: the build room.json pins, unpacked from the handed-in archive.
version=$(jq -r '.app.version // ""' rooms/anki/room.json)
want=$(jq -r '.app.sha256 // ""' rooms/anki/room.json)
[[ $version =~ ^[A-Za-z0-9._+-]{1,80}$ ]] || fail "room.json app.version is missing or has other characters than letters, digits and . _ + -"
[[ $want =~ ^[0-9a-f]{64}$ ]] || fail "room.json app.sha256 must be 64 lowercase hex characters"
pin_file=$app/PIN
tree=$app/tree
have=''
if plain_file "$pin_file"; then have=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
if [[ $have == "$version $want" && -d $tree && ! -L $tree && -x $tree/python/bin/python3 \
      && -f $tree/app_packages/anki/_rsbridge.so ]]; then
  :                                   # the pinned build is there
else
  archive=''
  while IFS= read -r -d '' f; do
    plain_file "$f" || continue
    if [[ $(sha256sum -- "$f" | cut -d' ' -f1) == "$want" ]]; then archive=$f; break; fi
  done < <(find "$hand" -maxdepth 1 -type f -name '*.tar.zst' -print0 2>/dev/null)
  if [[ -z $archive ]]; then
    echo "anki: note: Anki $version is not in $hand yet (no *.tar.zst there has the pinned SHA-256); hand it in from your workstation with rooms/anki/tools/handin.sh <archive>, then run up again"
  else
    command -v zstd >/dev/null 2>&1 || fail "zstd is missing on the server (Anki's archive is packed with it): nothing was changed"
    new=$app/tree.new
    old=$app/tree.old
    for d in "$new" "$old"; do
      [[ ! -L $d ]] || fail "$d is a symlink: remove it and run up again"
      rm -rf -- "$d"
    done
    mkdir "$new"
    # the archive is the pinned one (its hash was just compared); members keep
    # no owner, and tar itself refuses a name that leaves the folder. The
    # desktop window's toolkit libraries and the build's manuals and headers
    # are left packed.
    tar -I 'zstd -d --long=31' -xf "$archive" -C "$new" --no-same-owner --strip-components=1 \
        --exclude='*/app_packages/PyQt6' --exclude='*/app_packages/PyQt6/*' \
        --exclude='*/python/share/*' --exclude='*/python/include/*'
    [[ -x $new/python/bin/python3 && -f $new/app_packages/anki/_rsbridge.so ]] \
      || fail "the archive with the pinned hash holds no python/bin/python3 and app_packages/anki: nothing was changed"
    [[ ! -L $tree ]] || fail "$tree is a symlink: remove it and run up again"
    rm -f -- "$pin_file"                # no PIN while the build is being changed
    if [[ -e $tree ]]; then mv -T -- "$tree" "$old"; fi
    mv -T -- "$new" "$tree"; new=''
    rm -rf -- "$old"
    tmp=$(mktemp -p "$app")
    printf '%s %s\n' "$version" "$want" > "$tmp"
    chmod 644 "$tmp"
    mv -T -- "$tmp" "$pin_file"; tmp=''
    echo "anki: unpacked Anki $version ($(find "$tree" -type f | wc -l) files) from the handed-in archive"
  fi
fi

# 3. The code hash: the same command core/codehash.py documents, then the PIN.
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi
code=$(cd rooms/anki && find app www -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/anki could not be computed"
pin_now=''
if plain_file "$pin_file"; then pin_now=$(head -c 200 -- "$pin_file" | head -n 1 || true); fi
mark="$code ${pin_now:-no build}"

old_mark=''
if plain_file "$sha_file"; then old_mark=$(head -c 400 -- "$sha_file" | head -n 1 || true); fi
[[ $old_mark == "$mark" ]] && exit 0

# The code or the build changed: restart the running room so that it loads
# them (a restart ends no login: sessions live in room.db), then record it.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-anki$' 2>/dev/null || true) ]]; then
  docker restart -t 40 spielhaus-anki >/dev/null
  echo "anki: restarted the room to load the changed code or build"
fi
tmp=$(mktemp -p "$dir")
printf '%s\n' "$mark" > "$tmp"
mv -T -- "$tmp" "$sha_file"; tmp=''
echo "anki: recorded the code hash in $sha_file"
