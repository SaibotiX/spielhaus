#!/usr/bin/env bash
# rooms/manga/test.sh — a quick check that the Manga room works.
# Run it with: bin/spielhaus test manga
# It prints one PASS, FAIL or SKIP line per check and a RESULT line at the end.
# It reads no password and prints none.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
room='manga'
pass=0 fail=0 skip=0
ok()   { echo "PASS $room $*"; pass=$((pass + 1)); }
bad()  { echo "FAIL $room $*"; fail=$((fail + 1)); }
skip() { echo "SKIP $room $*"; skip=$((skip + 1)); }
done_() { echo "RESULT $room pass=$pass fail=$fail skip=$skip"; ((fail == 0)); exit; }

# container <name>: it runs, and it is healthy if it has a health check
container() {
  local state health
  state=$(docker inspect -f '{{.State.Status}}' "$1" 2>/dev/null) || { bad "$1 is missing"; return 1; }
  [[ $state == running ]] || { bad "$1 is $state"; return 1; }
  health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$1")
  case $health in
    ''|healthy) ok "$1 is running${health:+ and healthy}";;
    *) bad "$1 is $health";;
  esac
}
# in_tunnel <name>: the container has no network of its own; it uses the VPN tunnel's
in_tunnel() {
  local mode
  mode=$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$1" 2>/dev/null)
  if [[ $mode == container:* ]]; then ok "$1 goes out through the VPN tunnel"; else bad "$1 is not inside the VPN tunnel ($mode)"; fi
}
# page <path or URL>: it answers (a login page or a redirect counts)
page() {
  local url=$1 code
  [[ $url == http* ]] || url="http://127.0.0.1:8083$url"
  code=$(curl -s -o /dev/null -m 20 -w '%{http_code}' "$url" 2>/dev/null) || true
  case $code in
    2??|3??|401) ok "${url#http://127.0.0.1:808?} answers (HTTP $code)";;
    *) bad "${url#http://127.0.0.1:808?} answers HTTP ${code:-000}";;
  esac
}


[[ -e rooms/$room/.disabled ]] && { skip "the room is disabled (bin/spielhaus enable $room)"; done_; }
if [[ $(docker inspect -f '{{.State.Status}}' spielhaus-manga 2>/dev/null) != running ]]; then
  skip "the room is asleep (bin/spielhaus wake manga)"; done_
fi

container spielhaus-manga
container spielhaus-manga-relay
in_tunnel spielhaus-manga
page /manga/

done_
