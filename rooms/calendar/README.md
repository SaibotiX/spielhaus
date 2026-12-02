# Calendar

A calendar and contacts account for your devices (CalDAV and CardDAV).

## Open it

Go to your Spielhaus address and add `/calendar/`.

## Log in

User `CALENDAR_USER`, password `CALENDAR_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- In your calendar app, add a CalDAV account (and CardDAV for contacts).
- Server: your Spielhaus address with `/calendar/`. Use the user and password above.
- After `bin/spielhaus secrets rotate calendar`, type the new password into each client's account.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test calendar     # quick check
bin/spielhaus logs calendar     # recent logs
bin/spielhaus up calendar       # restart and apply changes
```
