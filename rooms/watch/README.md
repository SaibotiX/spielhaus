# Watch

Watch your films and series in the browser or in an app (Jellyfin).

## Open it

Go to your Spielhaus address and add `/watch/`.

## Log in

User `WATCH_USER`, password `WATCH_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- On a TV or another device, install the Jellyfin app.
- Server: your Spielhaus address with `/watch`. Use the login above.
- New films and episodes from **Movies** and **Series** show up by themselves.
- On its first start the room sets Jellyfin to English and to US metadata (country for ratings and release dates). Both can be changed in Jellyfin's dashboard; the room does not set them again.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test watch     # quick check
bin/spielhaus logs watch     # recent logs
bin/spielhaus up watch       # restart and apply changes
```
