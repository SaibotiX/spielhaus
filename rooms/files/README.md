# Files

Your library as folders in the browser: upload, move, rename, delete.

## Open it

Go to `https://<server name>:8444/files/` (the documents door).

## Log in

User `FILES_USER`, password `FILES_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Drag files into the page to upload them.
- You can also mount it as a network drive (WebDAV) at the same address with the same login.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test files     # quick check
bin/spielhaus logs files     # recent logs
bin/spielhaus up files       # restart and apply changes
```
