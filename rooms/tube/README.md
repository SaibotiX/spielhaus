# Tube

Save videos from the web and follow channels and playlists.

## Open it

Go to `https://<server name>:8444/tube/` (the documents door).

## Log in

No login of its own. Only you can reach it, through Tailscale.

## Good to know

- Paste a video, channel or playlist link and press **Add**.
- If YouTube refuses downloads, move to another VPN exit: `bin/spielhaus relay hop`.
- Internet: only through the VPN tunnel.

## When something is wrong

```sh
bin/spielhaus test tube     # quick check
bin/spielhaus logs tube     # recent logs
bin/spielhaus up tube       # restart and apply changes
```
