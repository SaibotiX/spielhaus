# Anki

Anki flashcards in your browser, synced with AnkiWeb.

## Open it

Go to `https://<server name>:8444/anki/` (the documents door).

## Log in

Password `ANKI_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## First start

Anki itself is not in the image, and the server fetches nothing for it. Hand it in once from your workstation:

1. Download Anki's official Linux build, `anki-<version>-linux-x86_64.tar.zst`, from Anki's release page. The version and its SHA-256 are the `app` entry of `rooms/anki/room.json`.
2. On your workstation: `rooms/anki/tools/handin.sh <archive.tar.zst>` (it uses the ssh alias `spielhaus`).
3. On the server: `bin/spielhaus up anki`. The room checks the hash again and unpacks the build.

## A newer Anki

Change `app.version` and `app.sha256` in `rooms/anki/room.json` together, hand the new archive in as above, then `bin/spielhaus up anki`.

## Trying the room on a local machine

`python3 rooms/anki/tools/trial.py --app <folder>` runs the room on 127.0.0.1 without the server. `<folder>` holds the build unpacked as the server unpacks it: `tree/` (the archive's contents without its top folder, with `python/` and `app_packages/` in it) and the one-line file `PIN` (`<version> <sha256>`). Add `--sync-server` to sync with a sync server of the build instead of AnkiWeb.

## Lending the screens

Other rooms behind the same door (the World room) may show the room's screens in a frame and read what was studied, through `/anki/api/studied` and `/anki/api/lent/...`. They only read; the login and the engine are lent to nobody.

## Good to know

- Open the **Sync** screen and log in to AnkiWeb once. Your AnkiWeb password is not stored.
- Study as usual. Sync often, as you would in the desktop app.
- Cards' own scripts are held back until you allow them on the **Files** screen. Allow them only for decks you trust.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test anki     # quick check
bin/spielhaus logs anki     # recent logs
bin/spielhaus up anki       # restart and apply changes
```

If Anki's engine is not running, the room starts it again by itself; the room's pages say what is missing.
