# Butler

Runs errands in the other rooms for the AI room: adds films, series, music and books, follows downloads, starts scans. It holds the rooms' keys, so the AI room never sees them.

## Open it

There is no page to open.

## Log in

No login. It has no page to visit.

## Good to know

- Nothing to set up. It reads the other rooms' keys from `.env` when it starts.
- After you change a room's key by hand, run `bin/spielhaus up butler` so it gets the new one. (`secrets rotate` does this for you.)
- Internet: none. The room cannot reach the internet.

## When something is wrong

```sh
bin/spielhaus test butler     # quick check
bin/spielhaus logs butler     # recent logs
bin/spielhaus up butler       # restart and apply changes
```
