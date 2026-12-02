# Series

Pick TV series to download. Episodes show up in the **Watch** room.

## Open it

Go to your Spielhaus address and add `/series`.

## Log in

User `SERIES_USER`, password `SERIES_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. Connect it to **Indexers** and add a download client (Torrents or Usenet) under **Settings → Download Clients**.
- Search for a series and add it.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test series     # quick check
bin/spielhaus logs series     # recent logs
bin/spielhaus up series       # restart and apply changes
```
