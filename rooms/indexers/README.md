# Indexers

One place for your indexers. Movies, Series, Music and Books search through it.

## Open it

Go to your Spielhaus address and add `/indexers`.

## Log in

User `INDEXERS_USER`, password `INDEXERS_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. Add your own indexers under **Indexers**.
- Connect the other rooms under **Settings → Apps** so they can use them.
- For the butler's grabs, add three download clients under **Settings → Download Clients**, with exactly these names and categories: `SABnzbd` (Usenet, category `manga`), `SABnzbd inbox` (Usenet, category `inbox`) and `qBittorrent` (torrents, category `inbox`).
- You can also search and grab by hand.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test indexers     # quick check
bin/spielhaus logs indexers     # recent logs
bin/spielhaus up indexers       # restart and apply changes
```
