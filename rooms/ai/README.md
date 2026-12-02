# AI

Claude Code in a terminal in your browser. It can also run workflows for the Hub and the World room.

## Open it

Go to `https://<server name>:8444/ai/` (the documents door).

## Log in

Password `AI_PASSWORD` (in `.env` on the server). See it on the server with `bin/spielhaus secrets show --reveal`.

## Good to know

- Open the **Terminal** tab and log in to your claude.ai account once. The login stays on the server.
- There is no API key to set.
- To update Claude Code: change the three `AI_CLAUDE_*` lines in `.env` together, then `bin/spielhaus up ai`.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test ai     # quick check
bin/spielhaus logs ai     # recent logs
bin/spielhaus up ai       # restart and apply changes
```
