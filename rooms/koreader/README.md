# KOReader

The KOReader e-book reader in your browser. With the Yomu plugin of [reader-for-japanese](https://github.com/SaibotiX/reader-for-japanese) you can read Japanese books sentence by sentence.

## Open it

Go to `https://<server name>:8444/koreader/` (the documents door).

## Log in

Password `KOREADER_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## First start

KOReader itself is not in the image, and the server fetches nothing for it. Hand it in once from your workstation:

1. Download KOReader's Linux build, `koreader-linux-<machine>-<version>.tar.xz`, from KOReader's release page or its nightly builds. The version and its SHA-256 are the `app` entry of `rooms/koreader/room.json`.
2. On your workstation: `rooms/koreader/tools/handin.sh app <archive.tar.xz>` (it uses the ssh alias `spielhaus`; `SPIELHAUS_SSH` names another). It refuses a file whose SHA-256 is not the pin.
3. On the server: `bin/spielhaus up koreader`. The room checks the hash again and unpacks the build.

Then, as you need them, from your workstation:

- `rooms/koreader/tools/handin.sh plugin <path>/yomu.koplugin`: the Yomu plugin, the folder `src/yomu.koplugin` of [reader-for-japanese](https://github.com/SaibotiX/reader-for-japanese).
- `rooms/koreader/tools/handin.sh dict <folder>`: StarDict dictionaries, one dictionary's folder (with its `.ifo` file) or a folder of such folders.
- `rooms/koreader/tools/handin.sh font <file or folder>`: fonts (`.ttf`, `.otf`, `.ttc`).
- `rooms/koreader/tools/handin.sh list`: what the server holds.

A plugin, dictionary or font of the same name is replaced. After these, restart KOReader from the room's menu (⋯, Restart KOReader). For a newer KOReader, change `app.version` and `app.sha256` in `rooms/koreader/room.json` together, then hand it in as above.

## Good to know

- Open a book from your library and read.
- KOReader itself has no login of its own.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test koreader     # quick check
bin/spielhaus logs koreader     # recent logs
bin/spielhaus up koreader       # restart and apply changes
```
