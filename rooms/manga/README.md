# Manga

Pick manga to read and download. Chapters show up in the **Read** room.

## Open it

Go to `https://<server name>:8444/manga/` (the documents door).

## Log in

User `MANGA_USER`, password `MANGA_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room sleeps by default. Start it with `bin/spielhaus wake manga`, stop it with `bin/spielhaus sleep manga`.
- It ships with no sources. Extensions are unsigned code from third parties that runs on your server, so add only stores you trust: put their URLs in `MANGA_EXTENSION_STORES` in `.env`, then `bin/spielhaus up manga`.
- It runs in the second VPN tunnel (the browser tunnel), which it shares with the swarm room, away from the other rooms.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test manga     # quick check
bin/spielhaus logs manga     # recent logs
bin/spielhaus up manga       # restart and apply changes
```
