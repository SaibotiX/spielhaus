#!/usr/bin/env bash
# rooms/calendar/init.sh — runs before every `up`, as the server's account.
# Creates the room's directories, writes the users file data/calendar/users
# (one line `CALENDAR_USER:<hash of CALENDAR_PASSWORD>`) and renders
# Radicale's configuration data/calendar.config/config from
# rooms/calendar/seed/config. Both are rendered on EVERY `up`, because the
# login is applied at every start, and each is replaced
# only when its content changed; then the running room is restarted (a
# restart ends nothing a CalDAV client notices: it simply syncs again). The hash is
# re-made only when the password changed: its fingerprint is kept in a
# comment of the rendered configuration (the notify room's pattern), so a
# salted hash does not restart the room on every `up`. The password reaches
# the hashing tool on stdin, never on a command line or in a log line.
# data/ is written by containers, so every path in it is treated as hostile
# (the room contract). Idempotent.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

# The hash method, also Radicale's `htpasswd_encryption`: bcrypt, made by the
# pinned image's own Radicale interpreter /venv/bin/python and its bcrypt
# module (the module Radicale checks bcrypt hashes with; the image's system
# python3 has no bcrypt).
hash_method=bcrypt

dir=data/calendar
confdir=data/calendar.config        # beside $dir, never inside it: the container can write $dir (compose.yaml)
cfg=$confdir/config
users=$dir/users
image=$(sed -nE 's/^[[:space:]]*image:[[:space:]]*([^[:space:]#]+).*/\1/p' rooms/calendar/compose.yaml | head -1)
# shellcheck disable=SC2016  # a regular expression, not a shell expansion
hash_re='^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$'

fail() { echo "FAIL calendar $*" >&2; exit 1; }
[[ -n ${CALENDAR_PASSWORD:-} ]] || fail "CALENDAR_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ ${CALENDAR_USER:-} =~ ^[a-z][a-z0-9_-]*$ ]] || fail "CALENDAR_USER is empty or not lowercase letters, digits, _ and - (run bin/spielhaus secrets init)"
[[ -n $image ]] || fail "no image line in rooms/calendar/compose.yaml"

# Every bind-mount source (Docker would create a missing one as root) and
# Radicale's storage folder. The config directory must be a real folder.
[[ ! -L $confdir ]] || fail "$confdir is a symlink: remove it and run up again"
mkdir -p "$dir" "$confdir" "$dir/collections"
for f in "$cfg" "$users"; do
  if [[ -L $f || ( -e $f && ! -f $f ) ]]; then
    fail "$f is not a regular file: remove it and run up again"
  fi
done

fingerprint() { printf '%s:%s:%s' "$CALENDAR_USER" "$1" "$CALENDAR_PASSWORD" | sha256sum | cut -d' ' -f1; }

# Reuse the stored hash only if the fingerprint in the rendered configuration
# proves it belongs to the current user and password (a hash written into
# the users file by anyone else fails this).
password_hash=''
if [[ -f $users && -f $cfg ]]; then
  line=$(head -n 1 -- "$users" || true)
  old_user=${line%%:*}
  old_hash=${line#*:}
  old_fp=$(sed -nE 's/^# users-fingerprint: ([0-9a-f]{64})$/\1/p' "$cfg" | head -1 || true)
  if [[ $old_user == "$CALENDAR_USER" && $old_hash =~ $hash_re && -n $old_fp \
        && $old_fp == "$(fingerprint "$old_hash")" ]]; then
    password_hash=$old_hash
  fi
fi
if [[ -z $password_hash ]]; then
  # The image's Radicale interpreter reads the password from stdin (printf is
  # a shell builtin, so no process lists the value) and prints only the hash.
  # No UID or GID variable is set: the image's entrypoint would try to
  # rewrite its passwd file for them.
  # shellcheck disable=SC2016  # Python code, not a shell expansion
  out=$(printf '%s\n' "$CALENDAR_PASSWORD" |
        docker run --rm -i --network none --user "${PUID}:${PGID}" --cap-drop ALL \
          --security-opt no-new-privileges:true --memory 64m --entrypoint /venv/bin/python "$image" \
          -c 'import sys, bcrypt; pw = sys.stdin.buffer.readline().rstrip(b"\n"); print(bcrypt.hashpw(pw, bcrypt.gensalt(rounds=12)).decode())' \
          2>&1) || true
  password_hash=$(grep -E "$hash_re" <<<"$out" | tail -1 || true)
  if [[ -z $password_hash ]]; then
    echo "FAIL calendar no $hash_method hash could be made; the tool's last lines:" >&2
    tail -3 <<<"$out" >&2
    exit 1
  fi
fi
users_fingerprint=$(fingerprint "$password_hash")
export hash_method users_fingerprint

# Render both files into temporary files next to the targets, then move each
# into place only when its content differs.
utmp=$(mktemp -p "$dir")
ctmp=$(mktemp -p "$confdir")         # made where the container cannot write, like the file it becomes
trap 'rm -f -- "$utmp" "$ctmp"' EXIT
printf '%s:%s\n' "$CALENDAR_USER" "$password_hash" > "$utmp"
# shellcheck disable=SC2016  # the variable list is for envsubst, not the shell
envsubst '${hash_method} ${users_fingerprint}' < rooms/calendar/seed/config > "$ctmp"
changed=0
if ! { [[ -f $users ]] && cmp -s -- "$utmp" "$users"; }; then
  mv -T -- "$utmp" "$users"
  echo "calendar: rendered $users"
  changed=1
fi
if ! { [[ -f $cfg ]] && cmp -s -- "$ctmp" "$cfg"; }; then
  mv -T -- "$ctmp" "$cfg"
  echo "calendar: rendered $cfg"
  changed=1
fi
((changed)) || exit 0
if [[ -n $(docker ps -q --filter 'name=^spielhaus-calendar$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-calendar >/dev/null
  echo "calendar: restarted Radicale to load the new login and configuration"
fi
