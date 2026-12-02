# Listen

Your music library: play it in the browser or in an app.

## Open it

Go to your Spielhaus address and add `/listen/`.

## Log in

User `LISTEN_USER`, password `LISTEN_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- On other devices, use any Subsonic-compatible app (Navidrome works with them).
- Server: your Spielhaus address with `/listen`. Use the login above.
- New music is found by itself after a short while.
- To change the password, change it in the web UI first, then put the same value into `LISTEN_PASSWORD` in `.env`.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test listen     # quick check
bin/spielhaus logs listen     # recent logs
bin/spielhaus up listen       # restart and apply changes
```
