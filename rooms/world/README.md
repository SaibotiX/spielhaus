# World

A small world to walk through. Each place in it is a game; the first is a duel in Japanese words taken from your own e-books. There is an open-air cinema with your films and a radio with your music.

## Open it

Go to `https://<server name>:8444/world/` (the documents door).

## Log in

Password `WORLD_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## First start

The room reads Japanese with files that the server never downloads. Hand them in once from your workstation:

1. Build the three language files of the Yomu plugin of [reader-for-japanese](https://github.com/SaibotiX/reader-for-japanese) as its README says: `ipadic.dat` (the tokenizer's dictionary), `word-levels.dat` and `jmdict-pos.dat`. They end up in its folder `src/yomu.koplugin/data/`.
2. `rooms/world/room.json` pins each of them by SHA-256 (`language`). A build of your own has hashes of its own: run `sha256sum ipadic.dat jmdict-pos.dat word-levels.dat` in that folder, put the three values into `language`, and bring the change to the server's checkout too. While a pin is empty, no language file is taken.
3. Get StarDict dictionaries: JMdict for words (required) and JMnedict for names (optional), one folder each with its `.ifo` file. The KOReader room can use the same folders.
4. On your workstation: `rooms/world/tools/handin.sh language <path>/src/yomu.koplugin/data` and `rooms/world/tools/handin.sh dict <folder>` (they use the ssh alias `spielhaus`; `SPIELHAUS_SSH` names another). `handin.sh language` refuses a file whose SHA-256 is not the pin; `handin.sh list` shows what the server holds.
5. On the server: `bin/spielhaus up world`. The room checks the hashes again, puts the files in place and restarts.

## Good to know

- Walk around and step into a place to play.
- It needs e-books in your library for the word duel.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test world     # quick check
bin/spielhaus logs world     # recent logs
bin/spielhaus up world       # restart and apply changes
```
