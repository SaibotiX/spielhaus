# Usenet

The Usenet download client: follow, pause and remove downloads.

## Open it

Go to your Spielhaus address and add `/usenet`.

## Log in

User `USENET_USER`, password `USENET_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. Add your own Usenet server under **Config → Servers**.
- Movies, Series, Music and Books send their downloads here once you connect them.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test usenet     # quick check
bin/spielhaus logs usenet     # recent logs
bin/spielhaus up usenet       # restart and apply changes
```
