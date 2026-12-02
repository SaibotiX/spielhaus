#!/usr/bin/env bash
# rooms/world/init.sh — runs before every `up`, as the server's account.
# Three things, in this order:
#   1. It refuses to start the room when a value it cannot run without is
#      empty (the room would restart forever), and makes the folders the
#      compose file binds: data/world (the room's state, mode 700),
#      data/world.hand with language/ and dict/ (what the operator hands in
#      with tools/handin.sh), data/world.language (what the room
#      reads Japanese with), data/ai.jobs (the AI room's jobs door) and
#      data/butler.radio (the butler's door for the radio), both mode 700:
#      those rooms' folders, which their init.sh makes the same way; this
#      room must start without either. Docker would create a missing bind
#      source as root.
#   2. The language files. room.json pins three data files of the Yomu
#      plugin of reader-for-japanese
#      (https://github.com/SaibotiX/reader-for-japanese) by SHA-256
#      ("language"): the tokenizer's dictionary (ipadic.dat) and two word
#      tables, as the plugin's build scripts make them. When data/world.language
#      does not hold exactly those yet and all three lie in
#      data/world.hand/language with the pinned hashes, they are copied
#      there and data/world.language/PIN names them. A file with another
#      hash is never taken, and while a pin is empty none is taken. Without
#      them the room starts all the same and says in its options what is
#      missing. Nothing is fetched: the room has no way out, and the host
#      never fetches.
#   3. The code hash rule: it hashes rooms/world/app and rooms/world/www
#      exactly as the room does at start (app/core/codehash.py), adds the
#      PIN and a fingerprint of the handed-in dictionaries (their files'
#      names, sizes and dates), compares the result with
#      data/world/.code-sha, and when it differs restarts the running
#      container and records the new value. Why: `up` recreates a container
#      only when its compose configuration changed; the code, the language
#      files and the dictionaries are read-only mounts the room opens once,
#      so a change to any of them would otherwise keep running the old one.
#      (A restart ends a duel that is being played; nothing else is lost.)
# data/ is written by containers, so every path in it is treated as hostile:
# nothing here goes through a symlink. Idempotent; reads no secret value
# except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/world
hand=data/world.hand
language=data/world.language
sha_file=$dir/.code-sha
new='' tmp=''                       # what an unfinished run leaves behind
cleanup() {
  [[ -z $new ]] || rm -rf -- "$new"
  [[ -z $tmp ]] || rm -f -- "$tmp"
}
trap cleanup EXIT
fail() { echo "FAIL world $*" >&2; exit 1; }
# real_dir <path>: make it when missing; refuse a link or anything that is no folder
real_dir() {
  [[ ! -L $1 ]] || fail "$1 is a symlink: remove it and run up again"
  [[ ! -e $1 || -d $1 ]] || fail "$1 is not a directory: remove it and run up again"
  mkdir -p "$1"
}
# plain_file <path>: 0 when it is a regular file and no link
plain_file() { [[ -f $1 && ! -L $1 ]]; }

# 1. The values and the folders.
[[ -n ${WORLD_PASSWORD:-} ]] || fail "WORLD_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ -n ${WORLD_API_KEY:-} ]] || fail "WORLD_API_KEY is empty (run bin/spielhaus secrets init)"
for d in "$dir" "$hand" "$hand/language" "$hand/dict" "$language" data/ai.jobs data/butler.radio; do real_dir "$d"; done
chmod 700 "$dir" data/ai.jobs data/butler.radio
# The library sections the room mounts read-only (the books for the game,
# the music for the radio, the films for the screens of the world): Docker
# would create a missing one as root inside the sealed library, so the room
# is not started without them (a section is made only by the operator:
# bin/spielhaus, SEALED).
for section in books music tv movies tube; do
  [[ -d data/library/$section && ! -L data/library/$section ]] \
    || fail "data/library/$section is missing or a symlink (a library section is made only by the operator)"
done

# 2. The language files room.json pins, from what was handed in.
names=(ipadic.dat jmdict-pos.dat word-levels.dat)
want='' unpinned=''
for name in "${names[@]}"; do
  sum=$(jq -r --arg n "$name" '.language[$n] // ""' rooms/world/room.json)
  if [[ -z $sum ]]; then unpinned+=" $name"; continue; fi
  [[ $sum =~ ^[0-9a-f]{64}$ ]] || fail "room.json language.$name must be 64 lowercase hex characters"
  want+="$name $sum"$'\n'
done
pin_file=$language/PIN
have=''
if plain_file "$pin_file"; then have=$(head -c 600 -- "$pin_file" || true)$'\n'; fi
if [[ -n $unpinned ]]; then
  echo "world: note: room.json pins no SHA-256 for$unpinned yet, so no language file is taken; put the hashes of your build there (rooms/world/README.md, First start), then run up again"
elif [[ $have == "$want" ]] && plain_file "$language/ipadic.dat"; then
  :                                   # the pinned files are there
else
  ready=1
  for name in "${names[@]}"; do
    sum=$(jq -r --arg n "$name" '.language[$n]' rooms/world/room.json)
    if ! plain_file "$hand/language/$name" || [[ $(sha256sum -- "$hand/language/$name" | cut -d' ' -f1) != "$sum" ]]; then
      ready=0
    fi
  done
  if ((ready)); then
    new=$(mktemp -d -p "$language" .new.XXXXXX)
    for name in "${names[@]}"; do cp -- "$hand/language/$name" "$new/"; done
    printf '%s' "$want" > "$new/PIN"
    chmod 644 "$new"/*
    rm -f -- "$pin_file"              # no PIN while the files are being changed
    for name in "${names[@]}" PIN; do
      [[ ! -L $language/$name ]] || fail "$language/$name is a symlink: remove it and run up again"
      mv -T -- "$new/$name" "$language/$name"
    done
    rmdir -- "$new"; new=''
    echo "world: the language files are in place"
  else
    echo "world: note: the language files are not in $hand/language yet (or have other hashes than room.json pins); hand them in from a local machine with rooms/world/tools/handin.sh language <the Yomu plugin's data folder>, then run up again"
  fi
fi

# 3. The code hash: the same command core/codehash.py documents, then the
# PIN and the dictionaries' fingerprint.
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi
code=$(cd rooms/world && find app www -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
       xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
[[ $code =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/world could not be computed"
pin_now='no-language-files'
if plain_file "$pin_file"; then pin_now=$(sha256sum -- "$pin_file" | cut -d' ' -f1); fi
dicts_now=$(find "$hand/dict" -type f -printf '%P\t%s\t%T@\n' | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
mark="$code $pin_now $dicts_now"

old_mark=''
if plain_file "$sha_file"; then old_mark=$(head -c 400 -- "$sha_file" | head -n 1 || true); fi
[[ $old_mark == "$mark" ]] && exit 0

# The code, the language files or the dictionaries changed: restart the
# running room so that it loads them (a restart ends no login: sessions live
# in room.db), then record it.
if [[ -n $(docker ps -q --filter 'name=^spielhaus-world$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-world >/dev/null
  echo "world: restarted the room to load the changed code, language files or dictionaries"
fi
tmp=$(mktemp -p "$dir")
printf '%s\n' "$mark" > "$tmp"
mv -T -- "$tmp" "$sha_file"; tmp=''
echo "world: recorded the code hash in $sha_file"
