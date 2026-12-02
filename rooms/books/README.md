# Books

Pick e-books to download. Finished books show up in the **Read** room.

## Open it

Go to your Spielhaus address and add `/books/`.

## Log in

User `BOOKS_USER`, password `BOOKS_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- The room starts empty. In Bindery's settings, add your own indexer and a download client (Torrents or Usenet).
- Search for a book or an author and add it.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test books     # quick check
bin/spielhaus logs books     # recent logs
bin/spielhaus up books       # restart and apply changes
```
