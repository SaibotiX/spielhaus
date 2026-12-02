# Read

Books, comics and manga: read in the browser or in an app.

## Open it

Go to `https://<server name>:8444/read/` (the documents door).

## Log in

User `READ_USER`, password `READ_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Books from **Books** and chapters from **Manga** show up here.
- Reading apps can connect through OPDS. You find your OPDS link in Kavita's user settings.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test read     # quick check
bin/spielhaus logs read     # recent logs
bin/spielhaus up read       # restart and apply changes
```
