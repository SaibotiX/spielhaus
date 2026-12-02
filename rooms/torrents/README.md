# Torrents

The torrent download client: follow, pause and remove downloads.

## Open it

Go to your Spielhaus address and add `/torrents/`.

## Log in

User `TORRENTS_USER`, password `TORRENTS_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Movies, Series, Music and Books send their downloads here once you connect them.
- A torrent in the category **inbox** is saved to the inbox folder, which you see in **Files**.
- The room keeps the disk from filling up by itself.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test torrents     # quick check
bin/spielhaus logs torrents     # recent logs
bin/spielhaus up torrents       # restart and apply changes
```
