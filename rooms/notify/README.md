# Notify

Push messages from the house to your devices (ntfy).

## Open it

Go to `https://<server name>:8443/` (the notify door; ntfy lives at its root, not under a path).

## Log in

User `NOTIFY_USER`, password `NOTIFY_PASSWORD` (both in `.env` on the server). See them on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Install the ntfy app on each device that should get the messages.
- Add `https://<server name>:8443` as a server, log in, and subscribe to the topic `spielhaus`.
- Send yourself a test: `bin/spielhaus notify Test Hello`.
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test notify     # quick check
bin/spielhaus logs notify     # recent logs
bin/spielhaus up notify       # restart and apply changes
```
