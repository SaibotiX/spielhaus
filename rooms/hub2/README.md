# Hub

Your week, your files and your PDFs on one page.

## Open it

Go to `https://<server name>:8444/hub/` (the documents door).

## Log in

Password `HUB2_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Log in once per browser.
- Open a PDF from the file list to read it in the page.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test hub2     # quick check
bin/spielhaus logs hub2     # recent logs
bin/spielhaus up hub2       # restart and apply changes
```
