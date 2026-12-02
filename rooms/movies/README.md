# Movies

Pick films to download. Finished films show up in the **Watch** room.

## Open it

Go to your Spielhaus address and add `/movies`.

## Log in

User `MOVIES_USER`, password `MOVIES_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. Connect it to **Indexers** (from that room, under Settings → Apps) and add a download client (Torrents or Usenet) under **Settings → Download Clients**.
- Search for a film and add it.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test movies     # quick check
bin/spielhaus logs movies     # recent logs
bin/spielhaus up movies       # restart and apply changes
```
