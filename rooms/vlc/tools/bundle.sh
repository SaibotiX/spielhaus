#!/usr/bin/env bash
# rooms/vlc/tools/bundle.sh — run on your workstation: makes the archive of
# VLC that the VLC room runs, from Debian's own packages.
#
#   bundle.sh <folder>            makes <folder>/vlc-<version>-<machine>.tar.xz
#                                 and prints its SHA-256
#   bundle.sh <folder> --relock   the same, and takes the packages Debian
#                                 offers today as the new pin (tools/
#                                 packages.lock): a newer VLC
#
# The house's image for its own programs (the pinned python image, Debian
# inside) has no VLC, and the house builds no image. So VLC is brought the way
# the house brings every program that no pinned image holds: as an archive
# with a pinned hash, handed in from your workstation (tools/handin.sh) and
# unpacked read-only by init.sh.
#
# Where the bytes come from: Debian's archive, through apt, inside a
# container of that same pinned image. apt takes a package only when its
# signature chain ends at the Debian keyring the image carries, and it
# works out which packages VLC needs beside what the image already has
# (about 180). This script then compares every package's name, version and
# SHA-256 with tools/packages.lock and refuses any difference: the lock is
# the pin, and it changes only with --relock, on purpose. Nothing is
# installed and no package's own script is run: the packages are unpacked
# side by side into one folder, and what a run never reads (manuals,
# translations) is left out. VLC's list of its plugins is written into the
# folder, so a run does not have to look at every plugin when it starts.
#
# Needs Docker and a connection on this machine; nothing of the house is
# touched and nothing is sent anywhere. After it: put the version and the
# SHA-256 it prints into rooms/vlc/room.json ("app"), commit the lock, and
# hand the archive in (tools/handin.sh).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
room="$(dirname "$here")"
lock="$here/packages.lock"
# what is asked of Debian: VLC without its windows, and two fonts for the
# subtitles VLC draws itself (Latin, and Japanese)
packages="vlc-bin vlc-plugin-base fonts-dejavu-core fonts-ipafont-gothic"
die() { echo "bundle: $*" >&2; exit 1; }

out=${1:-}
relock=0; [[ ${2:-} == --relock ]] && relock=1
[[ -n $out && -d $out ]] || die "name the folder the archive is to be put into (it must exist)"
command -v docker >/dev/null || die "docker is missing on this machine"
image=$(sed -nE 's/^[[:space:]]*image:[[:space:]]*([^[:space:]#]+).*/\1/p' "$room/compose.yaml" | head -n 1)
[[ $image == *:* ]] || die "no pinned image found in rooms/vlc/compose.yaml"
out=$(cd "$out" && pwd)
work=$(mktemp -d -p "$out" .bundle.XXXXXX)
trap 'rm -rf -- "$work"' EXIT

echo "bundle: asking Debian for $packages, inside $image"
docker run --rm -e PACKAGES="$packages" -e OWNER="$(id -u):$(id -g)" -v "$work":/out "$image" sh -ec '
  apt-get update -q >/dev/null
  # --download-only: nothing is installed, no package script runs
  apt-get install -y -q --no-install-recommends --download-only $PACKAGES >/dev/null
  cd /var/cache/apt/archives
  for deb in *.deb; do
    printf "%s %s %s\n" "$(dpkg-deb -f "$deb" Package)" "$(dpkg-deb -f "$deb" Version)" "$(sha256sum "$deb" | cut -d" " -f1)"
  done | LC_ALL=C sort > /out/PACKAGES
  mkdir /out/vlc
  for deb in *.deb; do dpkg-deb -x "$deb" /out/vlc; done
  cp /out/PACKAGES /out/vlc/PACKAGES
  cd /out/vlc
  rm -rf usr/share/doc usr/share/man usr/share/locale usr/share/lintian usr/share/bug usr/share/menu \
         usr/share/applications usr/share/icons usr/share/pixmaps usr/share/metainfo usr/share/info
  libs=$(dirname "$(ls -d usr/lib/*/vlc/plugins | head -n 1)")
  libs=$(dirname "$libs")
  # every library a plugin asks for is in the folder (the sound servers of a desk are not, and are not needed)
  missing=$(for so in "$libs"/vlc/plugins/*/*.so usr/bin/vlc; do
              LD_LIBRARY_PATH="/out/vlc/$libs" ldd "$so" 2>/dev/null | grep "not found" | sed "s#^#$(basename "$so"):#"
            done | grep -v -E "^libpulse|^libjack|libvlc_pulse|libpulsecommon" || true)
  [ -z "$missing" ] || { echo "bundle: libraries are missing:"; echo "$missing"; exit 1; }
  LD_LIBRARY_PATH="/out/vlc/$libs" "$libs/vlc/vlc-cache-gen" "/out/vlc/$libs/vlc/plugins" >/dev/null 2>&1
  [ -s "$libs/vlc/plugins/plugins.dat" ] || { echo "bundle: VLC wrote no list of its plugins"; exit 1; }
  chown -R "$OWNER" /out
' || die "the packages could not be fetched and unpacked"

count=$(wc -l < "$work/PACKAGES")
version=$(awk '$1 == "vlc-bin" {print $2}' "$work/PACKAGES")
[[ $version =~ ^[A-Za-z0-9][A-Za-z0-9.+~:-]{0,60}$ ]] || die "Debian named no version for vlc-bin"
if ((relock)); then
  { echo "# rooms/vlc/tools/packages.lock — the Debian packages the room's VLC is made of: name, version, SHA-256."
    echo "# Written by tools/bundle.sh --relock for the image $image; bundle.sh refuses any other set."
    cat "$work/PACKAGES"; } > "$lock"
  echo "bundle: took today's $count packages as the new pin ($lock)"
elif [[ ! -f $lock ]]; then
  die "there is no tools/packages.lock yet: run with --relock to take today's packages as the pin"
elif ! diff -q <(grep -v '^#' "$lock") "$work/PACKAGES" >/dev/null; then
  echo "bundle: Debian's packages differ from the pin; by name:" >&2
  diff <(grep -v '^#' "$lock" | cut -d' ' -f1,2) <(cut -d' ' -f1,2 "$work/PACKAGES") | grep '^[<>]' | head -n 30 >&2 || true
  die "nothing was made. A newer VLC is a new pin: bundle.sh <folder> --relock, then room.json"
fi

machine=$(find "$work/vlc/usr/lib" -mindepth 3 -maxdepth 3 -type d -path '*/vlc/plugins' | head -n 1 |
          sed -E 's#.*/usr/lib/([^/]+)/vlc/plugins#\1#; s/-linux-gnu$//')
[[ $machine =~ ^[a-z0-9_]{2,20}$ ]] || die "the kind of machine the packages are for could not be told"
name="vlc-${version//[:~]/_}-$machine.tar.xz"
# names in order and no owner: the archive says nothing about this machine
tar --sort=name --owner=0 --group=0 --numeric-owner -C "$work" -cJf "$out/$name" vlc
sum=$(sha256sum "$out/$name" | cut -d' ' -f1)
echo "bundle: VLC $version"
echo "bundle: $count packages, $(du -sh "$work/vlc" | cut -f1) unpacked, $(du -h "$out/$name" | cut -f1) packed"
echo "bundle: made $out/$name"
echo "bundle: for rooms/vlc/room.json:  \"app\": { \"version\": \"$version\", \"sha256\": \"$sum\" }"
