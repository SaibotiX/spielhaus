# VLC

Play any film or song in your browser, also those the browser cannot play by itself. It remembers where you stopped, on every device.

## Open it

Go to `https://<server name>:8444/vlc/` (the documents door).

## Log in

Password `VLC_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## First start

VLC itself is not in the image, and the server fetches nothing for it. Make it once from Debian's packages and hand it in from your workstation:

1. On your workstation (it needs Docker and a connection): `rooms/vlc/tools/bundle.sh <folder>`. Inside the room's pinned image it downloads VLC and the libraries it needs from Debian's archive, compares every package with `rooms/vlc/tools/packages.lock`, and writes `<folder>/vlc-<version>-<machine>.tar.xz`. Nothing is installed.
2. Put the `app` line it prints (version and SHA-256 of that archive) into `rooms/vlc/room.json`, and the same on the server's checkout. Each archive has its own hash, so the pin is the one of the archive you made.
3. On your workstation: `rooms/vlc/tools/handin.sh <folder>/vlc-<version>-<machine>.tar.xz` (it uses the ssh alias `spielhaus`; `SPIELHAUS_SSH` names another). It refuses a file whose SHA-256 is not the pin.
4. On the server: `bin/spielhaus up vlc`. The room checks the hash again and unpacks the build.

Without it the room still plays what the browser plays by itself. `rooms/vlc/tools/handin.sh list` shows what the server holds. For a newer VLC: `rooms/vlc/tools/bundle.sh <folder> --relock` takes the packages Debian offers now as the new lock; then go on with step 2.

## Good to know

- Pick a film or song from your library and press play.
- Open it on another device to go on where you left off.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test vlc     # quick check
bin/spielhaus logs vlc     # recent logs
bin/spielhaus up vlc       # restart and apply changes
```
