# Music

Pick albums to download. Finished albums show up in the **Listen** room.

## Open it

Go to your Spielhaus address and add `/music`.

## Log in

User `MUSIC_USER`, password `MUSIC_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. Connect it to **Indexers** and add a download client (Torrents or Usenet) under **Settings → Download Clients**.
- Search for an artist and add it.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test music     # quick check
bin/spielhaus logs music     # recent logs
bin/spielhaus up music       # restart and apply changes
```
