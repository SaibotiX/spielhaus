#!/usr/bin/env bash
# rooms/world/tools/standin.sh — run on a local machine: the room in a stand-in
# house, to try what otherwise runs for the first time on the server:
# init.sh, the compose file with its limits and health check, wire.sh and
# test.sh.
#
#   standin.sh --language <folder> --dict <folder> --ebooks <folder>
#              [--music <folder>] [--films <folder>] [--keep]
#   standin.sh down       clear away a stand-in that was kept
#
#   --language   the Yomu plugin's data folder (the three pinned files)
#   --dict       StarDict dictionaries: one dictionary's folder, or a folder
#                of such folders
#   --ebooks     a folder with EPUBs
#   --music      a folder with music for the radio (without it the stand-in
#                house has none)
#   --films      a folder with films for the screens of the world, in the
#                folders tv, movies and tube as the house's library has them
#                (without it the stand-in house has none)
#   --keep       leave the room running at the end, for a closer look
#
# It copies this room into a folder that plays the repository root
# (~/.cache/spielhaus-world-standin) with an .env of made-up values, and
# then does what `bin/spielhaus up world` and `test world` do on the server:
# init.sh; the container from the room's own compose.yaml, on an internal
# Docker network that, like the house's plain network, has no route out; the
# hand-in, copied as handin.sh would; init.sh again; wire.sh; test.sh; a
# change of the code and init.sh once more, for the restart rule.
#
# The pinned image must be on this machine already: nothing is pulled. There
# is no Caddy here, so the two scripts are pointed at the container's own
# address; every row of test.sh must pass. It prints what the scripts print and
# one line per expectation, `ok` or `NOT`, and exits 1 when one did not
# hold. It refuses to run in a checkout that has an .env, or beside a
# container spielhaus-world that is not its own: that is the house itself.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
root="$(dirname "$(dirname "$room")")"
house="${XDG_CACHE_HOME:-$HOME/.cache}/spielhaus-world-standin"
project=world-standin
container=spielhaus-world
names=(ipadic.dat jmdict-pos.dat word-levels.dat)
missed=0
die() { echo "standin: $*" >&2; exit 1; }
usage() { sed -n '2,35p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 2; }
step() { printf '\n== %s\n' "$*"; }
# hold <what> <command...>: one line, and a count of what did not hold
hold() { if "${@:2}"; then echo "ok   $1"; else echo "NOT  $1"; missed=$((missed + 1)); fi; }
has() { [[ $2 == *"$1"* ]]; }                 # has <needle> <text>
compose() {
  docker compose -p "$project" --project-directory "$house" --env-file "$house/.env" \
    -f "$house/rooms/world/compose.yaml" -f "$house/standin.yaml" "$@"
}
clear_away() {
  if [[ -f $house/standin.yaml ]]; then compose down --remove-orphans >/dev/null 2>&1 || true; fi
  rm -rf -- "$house"
}
healthy() {                                   # the compose file's health check, at most 90 s
  for _ in $(seq 1 90); do
    [[ $(docker inspect -f '{{.State.Health.Status}}' "$container" 2>/dev/null) == healthy ]] && return 0
    sleep 1
  done
  return 1
}
started() { docker inspect -f '{{.State.StartedAt}}' "$container"; }
init() { bash "$house/rooms/world/init.sh" 2>&1; }
# pointed <wire.sh|test.sh> [arguments]: the server's script, with the
# container's own address in the place of Caddy's doors
pointed() {
  local script=$1 address
  shift
  address=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$container")
  sed -E "s#http://127\\.0\\.0\\.1:808[23]#http://$address:8094#g" \
    "$room/$script" > "$house/rooms/world/$script"
  grep -q -F "http://$address:8094" "$house/rooms/world/$script" \
    || die "$script names its doors in another way now: fit standin.sh to it"
  bash "$house/rooms/world/$script" "$@" 2>&1
}
# rows_fine <test.sh's output>: rows were printed, and none failed
rows_fine() {
  grep -q '^PASS world ' <<<"$1" && ! grep -q '^FAIL ' <<<"$1"
}

[[ ! -e $root/.env ]] || die "this checkout has an .env: it is the house itself. The stand-in is for a local machine"
for tool in docker jq curl python3; do command -v "$tool" >/dev/null || die "$tool is missing on this machine"; done
if [[ -n $(docker ps -a -q --filter "name=^$container\$") &&
      -z $(docker ps -a -q --filter "name=^$container\$" --filter "label=com.docker.compose.project=$project") ]]; then
  die "a container $container that is no stand-in exists here: it is not touched"
fi
if [[ ${1:-} == down ]]; then clear_away; echo "standin: cleared away"; exit 0; fi

language='' dict='' ebooks='' music='' films='' keep=0
while (($#)); do
  case $1 in
    --language) language=${2:-}; shift 2 || usage;;
    --dict) dict=${2:-}; shift 2 || usage;;
    --ebooks) ebooks=${2:-}; shift 2 || usage;;
    --music) music=${2:-}; shift 2 || usage;;
    --films) films=${2:-}; shift 2 || usage;;
    --keep) keep=1; shift;;
    *) usage;;
  esac
done
[[ -d $language && -d $dict && -d $ebooks ]] || usage
[[ -z $music || -d $music ]] || usage
[[ -z $films || -d $films ]] || usage
for name in "${names[@]}"; do [[ -f $language/$name ]] || die "$name is not in $language"; done
image=$(sed -n -E 's/^[[:space:]]+image:[[:space:]]+([^[:space:]#]+).*/\1/p' "$room/compose.yaml" | head -n 1)
[[ -n $image ]] || die "compose.yaml names no image"
docker image inspect "$image" >/dev/null 2>&1 || die "the pinned image $image is not on this machine, and nothing is pulled here"

# The stand-in house: this room, the e-books, the music, the films, made-up
# values, an internal network.
clear_away
trap '((keep)) || clear_away' EXIT
mkdir -p "$house/rooms" "$house/data/library/books" "$house/data/library/music"
for section in tv movies tube; do
  mkdir -p "$house/data/library/$section"
  if [[ -n $films && -d $films/$section ]]; then cp -a -- "$films/$section/." "$house/data/library/$section/"; fi
done
chmod 700 "$house"
cp -a -- "$room" "$house/rooms/world"
find "$house/rooms/world" -name __pycache__ -type d -prune -exec rm -rf {} +
cp -a -- "$ebooks/." "$house/data/library/books/"
if [[ -n $music ]]; then cp -a -- "$music/." "$house/data/library/music/"; fi
(umask 077; {
  printf 'PUID=%s\nPGID=%s\nTZ=UTC\nTS_OPERATOR_LOGIN=user@example.org\n' "$(id -u)" "$(id -g)"
  python3 -c 'import secrets
print("WORLD_PASSWORD=" + secrets.token_urlsafe(24))
print("WORLD_API_KEY=" + secrets.token_urlsafe(32))'
} > "$house/.env")
cat > "$house/standin.yaml" <<'YAML'
# the stand-in for the house's plain network: internal, so no route out
networks:
  default:
    name: world-standin-plain
    internal: true
    enable_ipv6: false
YAML

step "init.sh, with nothing handed in"
out=$(init) && rc=0 || rc=$?
echo "$out"
hold "init.sh ends well" test "$rc" = 0
hold "data/world is there with mode 700" test "$(stat -c %a "$house/data/world" 2>/dev/null)" = 700
hold "the folder of the AI room's jobs door is there with mode 700" test "$(stat -c %a "$house/data/ai.jobs" 2>/dev/null)" = 700

step "the room, started from its compose file"
if ! out=$(compose up -d --pull never 2>&1); then tail -n 5 <<<"$out"; fi
hold "the room is healthy without its language files" healthy

step "the hand-in, copied as handin.sh would, then init.sh again"
for name in "${names[@]}"; do cp -- "$language/$name" "$house/data/world.hand/language/"; done
if compgen -G "$dict/*.ifo" >/dev/null; then
  cp -a -- "$dict" "$house/data/world.hand/dict/"
else
  for d in "$dict"/*/; do
    if compgen -G "$d*.ifo" >/dev/null; then cp -a -- "${d%/}" "$house/data/world.hand/dict/"; fi
  done
fi
before=$(started)
out=$(init) && rc=0 || rc=$?
echo "$out"
hold "init.sh takes the pinned language files" has 'the language files are in place' "$out"
hold "and restarts the room" test "$(started)" != "$before"
hold "the room is healthy again" healthy

step "wire.sh"
out=$(pointed wire.sh) && rc=0 || rc=$?
echo "$out"
hold "wire.sh ends well" test "$rc" = 0
hold "and names the login for the list of credentials" has 'CREDENTIAL world ' "$out"
hold "the marker is there" test -f "$house/data/world/.wired"

step "test.sh"
out=$(pointed test.sh) && rc=0 || rc=$?
echo "$out"
hold "test.sh ends well" test "$rc" = 0
hold "every row passes" rows_fine "$out"

step "a change of the code, then init.sh: the restart rule"
before=$(started)
printf '\n/* a change made by the stand-in */\n' >> "$house/rooms/world/www/world.css"
out=$(init) && rc=0 || rc=$?
echo "$out"
hold "init.sh restarts the room" test "$(started)" != "$before"
hold "the room is healthy" healthy
before=$(started)
out=$(init) && rc=0 || rc=$?
hold "init.sh run once more does nothing" test "$rc$out$(started)" = "0$before"

step "the end"
docker stats --no-stream --format 'memory in use: {{.MemUsage}}' "$container"
if ((keep)); then echo "standin: kept in $house; 'standin.sh down' clears it away"; fi
if ((missed)); then echo "standin: $missed expectation(s) did NOT hold"; exit 1; fi
echo "standin: everything held"
