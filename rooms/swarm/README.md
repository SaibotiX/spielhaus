# Swarm

The house's own torrent index, built from the BitTorrent network (DHT). Every entry is checked for dead ends. It keeps descriptions only and downloads nothing.

## Open it

Go to `https://<server name>:8444/swarm/` (the documents door).

## Log in

Password `SWARM_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The crawl does not begin by itself. At first the room only measures the server without it; when you choose to, press **End the baseline, start the crawl** on the room's page. From then on the index fills over the days that follow.
- Optional: put your own TMDB key in `SWARM_TMDB_API_KEY` in `.env` so films and series are recognised by name. Without a key it asks nobody; with one, the titles it finds are sent to themoviedb.org.
- `SWARM_DB_PASSWORD` is set once when the database is made. Never change it.
- It runs in the second VPN tunnel, which it shares with the Manga room, away from the other rooms.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test swarm     # quick check
bin/spielhaus logs swarm     # recent logs
bin/spielhaus up swarm       # restart and apply changes
```
