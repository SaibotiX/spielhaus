#!/usr/bin/env bash
# rooms/notify/init.sh — runs before every `up`, as the server's account.
# Creates the room's directories and renders data/notify.config/server.yml from
# rooms/notify/seed/server.yml and .env. Unlike most seeds
# this file is rendered on EVERY `up`, because ntfy reads its users, grants
# and token from it at every start ("edit .env, up"). It is
# replaced only when its content changed, and then the running container is
# restarted, since a replaced bind-mounted file is only seen after a restart.
# The bcrypt hash of NOTIFY_PASSWORD is made by the pinned image's own
# `ntfy user hash` (password on stdin, never on a command line) and re-made
# only when the password changed. data/ is written by containers, so every
# path in it is treated as hostile (the room contract). Idempotent.
set -euo pipefail
cd "$(dirname "$0")/../.."          # repository root
set -a
# shellcheck disable=SC1091
. ./.env
set +a

dir=data/notify
confdir=data/notify.config          # beside $dir, never inside it: the container can write $dir (compose.yaml)
cfg=$confdir/server.yml
image=$(sed -nE 's/^[[:space:]]*image:[[:space:]]*([^[:space:]#]+).*/\1/p' rooms/notify/compose.yaml | head -1)
# shellcheck disable=SC2016  # a regular expression, not a shell expansion
bcrypt_re='\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}'

fail() { echo "FAIL notify $*" >&2; exit 1; }
[[ -n ${NOTIFY_USER:-} && -n ${NOTIFY_PASSWORD:-} ]] || fail "NOTIFY_USER or NOTIFY_PASSWORD is empty (run bin/spielhaus secrets init)"
[[ ${NOTIFY_TOKEN:-} =~ ^tk_[a-z0-9]{29}$ ]] || fail "NOTIFY_TOKEN is empty or has not ntfy's shape (run bin/spielhaus secrets init)"
[[ -n $image ]] || fail "no image line in rooms/notify/compose.yaml"

# Every bind-mount source (Docker would create a missing one as root). The
# cache lies beside $dir too.
mkdir -p "$dir" data/notify.cache "$confdir"

# The target must be absent or a plain file; never follow a symlink.
if [[ -L $cfg || ( -e $cfg && ! -f $cfg ) ]]; then
  fail "$cfg is not a regular file: remove it and run up again"
fi

fingerprint() { printf '%s:%s' "$1" "$NOTIFY_PASSWORD" | sha256sum | cut -d' ' -f1; }

# Reuse the stored hash only if its fingerprint proves it belongs to the
# current password (a hash written into the file by anyone else fails this).
password_hash=''
if [[ -f $cfg ]]; then
  old_hash=$(grep -oE "$bcrypt_re" "$cfg" | head -1 || true)
  old_fp=$(sed -nE 's/^# password-fingerprint: ([0-9a-f]{64})$/\1/p' "$cfg" | head -1 || true)
  if [[ -n $old_hash && -n $old_fp && $old_fp == "$(fingerprint "$old_hash")" ]]; then
    password_hash=$old_hash
  fi
fi
if [[ -z $password_hash ]]; then
  # `ntfy user hash` asks for the password and its confirmation; both come
  # from stdin (printf is a shell builtin, so no process lists the value).
  out=$(printf '%s\n%s\n' "$NOTIFY_PASSWORD" "$NOTIFY_PASSWORD" |
        docker run --rm -i --network none --user "${PUID}:${PGID}" --cap-drop ALL \
          --security-opt no-new-privileges:true --memory 64m "$image" user hash 2>&1) || true
  password_hash=$(grep -oE "$bcrypt_re" <<<"$out" | tail -1 || true)
  if [[ -z $password_hash ]]; then
    echo "FAIL notify \`ntfy user hash\` printed no bcrypt hash; its last lines:" >&2
    tail -3 <<<"$out" >&2
    exit 1
  fi
fi
password_fingerprint=$(fingerprint "$password_hash")
export password_hash password_fingerprint

# Render into a temporary file next to the target, then move it into place
# only when the content differs.
tmp=$(mktemp -p "$confdir")
trap 'rm -f "$tmp"' EXIT
# shellcheck disable=SC2016  # the variable list is for envsubst, not the shell
envsubst '${SPIELHAUS_HOST} ${NOTIFY_USER} ${NOTIFY_TOKEN} ${password_hash} ${password_fingerprint}' \
  < rooms/notify/seed/server.yml > "$tmp"
if [[ -f $cfg ]] && cmp -s "$tmp" "$cfg"; then
  exit 0
fi
mv -T "$tmp" "$cfg"
echo "notify: rendered $cfg"
if [[ -n $(docker ps -q --filter 'name=^spielhaus-notify$' 2>/dev/null || true) ]]; then
  docker restart -t 10 spielhaus-notify >/dev/null
  echo "notify: restarted ntfy to load the new configuration"
fi
