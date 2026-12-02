#!/usr/bin/env bash
# rooms/swarm/init.sh — runs before every `up`, as the server's account.
# Two things, in this order:
#   1. It refuses to start the room when a value it cannot run without is
#      empty (the room would restart forever), and makes the folders the
#      compose file binds, so that Docker never makes one as root:
#        data/swarm          the room's state                      (mode 700)
#        data/swarm.pg       the database's files                  (700)
#        data/swarm.sock     the database's socket file            (700)
#        data/swarm.ctl      the valve                             (700)
#        data/swarm.door     the door between the two programs     (700)
#        data/swarm.archive  the archived generations              (700)
#        data/swarm.host     what the house's sampler writes about every
#                            container (tick.sh); the room reads it (755)
#      The database's password is set when data/swarm.pg is first filled;
#      SWARM_DB_PASSWORD is never rotated afterwards.
#   2. The code hash rule: it hashes rooms/swarm/app and rooms/swarm/www
#      exactly as the room does at start (app/core/codehash.py), and
#      rooms/swarm/crawl beside them, compares both with data/swarm/.code-sha,
#      and restarts the containers that still run the old files: the room's
#      two programs for the first hash, the crawler's container for the
#      second. Why: `up` recreates a container only when its compose
#      configuration changed; the code is a read-only mount, so a change to
#      it would otherwise keep running the old one. A restart of the room's
#      program ends no login (sessions live in room.db) and no crawl (the
#      valve stays fresh for 90 seconds); a restart of the crawler's
#      container ends bitmagnet for the seconds it takes.
# data/ is written by containers, so every path in it is treated as hostile:
# nothing here goes through a symlink. Idempotent; reads no secret value
# except to check that it is not empty.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/swarm
sha_file=$dir/.code-sha
tmp=''
trap '[[ -z $tmp ]] || rm -f -- "$tmp"' EXIT
fail() { echo "FAIL swarm $*" >&2; exit 1; }
# real_dir <path>: make it when missing; refuse a link or anything that is no folder
real_dir() {
  [[ ! -L $1 ]] || fail "$1 is a symlink: remove it and run up again"
  [[ ! -e $1 || -d $1 ]] || fail "$1 is not a directory: remove it and run up again"
  mkdir -p "$1"
}

# 1. The values and the folders.
for v in SWARM_PASSWORD SWARM_API_KEY SWARM_DB_PASSWORD; do
  [[ -n ${!v:-} ]] || fail "$v is empty (run bin/spielhaus secrets init)"
done
for d in "$dir" data/swarm.pg data/swarm.sock data/swarm.ctl data/swarm.door data/swarm.archive data/swarm.host; do
  real_dir "$d"
done
chmod 700 "$dir" data/swarm.pg data/swarm.sock data/swarm.ctl data/swarm.door data/swarm.archive
chmod 755 data/swarm.host

# 2. The code hashes: the command core/codehash.py documents, and the same for crawl/.
if [[ -L $sha_file ]]; then
  fail "$sha_file is a symlink: remove it and run up again"
elif [[ -e $sha_file && ! -f $sha_file ]]; then
  fail "$sha_file is not a regular file: remove it and run up again"
fi
hash_of() {                         # hash_of <folder>...: one hash over the files of these folders of rooms/swarm
  (cd rooms/swarm && find "$@" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 |
     xargs -0 sha256sum | LC_ALL=C sort | sha256sum | cut -d' ' -f1)
}
code=$(hash_of app www)
crawl=$(hash_of crawl)
[[ $code =~ ^[0-9a-f]{64}$ && $crawl =~ ^[0-9a-f]{64}$ ]] || fail "the code hash of rooms/swarm could not be computed"
old_code='' old_crawl=''
if [[ -f $sha_file ]]; then read -r old_code old_crawl _ < <(head -c 400 -- "$sha_file"; echo) || true; fi
[[ $old_code == "$code" && $old_crawl == "$crawl" ]] && exit 0

running() { [[ -n $(docker ps -q --filter "name=^spielhaus-$1\$" 2>/dev/null || true) ]]; }
if [[ $old_code != "$code" ]]; then
  for c in swarm-probe swarm; do
    if running "$c"; then docker restart -t 20 "spielhaus-$c" >/dev/null; echo "swarm: restarted $c to load the changed code"; fi
  done
fi
if [[ $old_crawl != "$crawl" ]] && running swarm-crawl; then
  docker restart -t 40 spielhaus-swarm-crawl >/dev/null
  echo "swarm: restarted swarm-crawl to load the changed start script"
fi
tmp=$(mktemp -p "$dir")
printf '%s %s\n' "$code" "$crawl" > "$tmp"
mv -T -- "$tmp" "$sha_file"; tmp=''
echo "swarm: recorded the code hashes in $sha_file"
