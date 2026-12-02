# spielhaus

A self-hosted media server made of [Docker](https://github.com/moby/moby) containers: films, series, music, books, flashcards and files in one place. It is reachable only over a [Tailscale](https://github.com/tailscale/tailscale) network, and every service that touches the internet runs inside a [WireGuard](https://www.wireguard.com) VPN tunnel.

## What it does

Each service is a **room**: one folder under `rooms/` with its own compose file, route, room description (`room.json`) and setup scripts. The rooms run as one project of the [server](https://github.com/SaibotiX/server) platform, which provides the web front door ([Caddy](https://github.com/caddyserver/caddy), reachable only through Tailscale), the VPN tunnels ([gluetun](https://github.com/qdm12/gluetun) with WireGuard) and the `server` command that starts, tests, heals and updates the rooms. `bin/spielhaus` is this project's own command: it hands the general verbs to `server spielhaus <verb>` and adds its own (`relay`, `doctor --static`, `config`, `new`, `enable`, `disable`).

- No public ports. Access is only through Tailscale.
- Rooms that fetch anything reach the internet only through a VPN tunnel with a kill switch. Rooms that need no internet have no route out at all.
- Every container image is pinned.
- Unhealthy rooms are restarted, and the main tunnel can hop to another VPN exit when [YouTube](https://www.youtube.com) refuses the current one (`bin/spielhaus relay`).
- Secrets are generated into `.env` on the server and never committed.

Internet: **VPN** means the room reaches the internet only through a WireGuard tunnel; **none** means it has no route out.

| Room | What it does | Internet | Runs |
| --- | --- | --- | --- |
| Watch | Films and series | VPN | [Jellyfin](https://github.com/jellyfin/jellyfin) |
| VLC | Plays what browsers cannot, resumes across devices | none | [VLC](https://github.com/videolan/vlc) |
| Listen | Music | none | [Navidrome](https://github.com/navidrome/navidrome) |
| Read | Books and comics | none | [Kavita](https://github.com/Kareadita/Kavita) |
| KOReader | E-book reader in the browser | VPN | [KOReader](https://github.com/koreader/koreader) |
| Anki | Flashcards, synced with AnkiWeb | VPN | [Anki](https://github.com/ankitects/anki) |
| World | A small game world built from your own library | none | own code |
| Movies | Film downloads | VPN | [Radarr](https://github.com/Radarr/Radarr) |
| Series | Series downloads | VPN | [Sonarr](https://github.com/Sonarr/Sonarr) |
| Music | Music downloads | VPN | [Lidarr](https://github.com/Lidarr/Lidarr) |
| Books | Book downloads | VPN | [Bindery](https://github.com/vavallee/bindery) |
| Manga | Manga downloads | VPN | [Suwayomi-Server](https://github.com/Suwayomi/Suwayomi-Server) |
| Tube | Video downloads | VPN | [MeTube](https://github.com/alexta69/metube) |
| Indexers | Search across indexers | VPN | [Prowlarr](https://github.com/Prowlarr/Prowlarr) |
| Usenet | Usenet client | VPN | [SABnzbd](https://github.com/sabnzbd/sabnzbd) |
| Torrents | Torrent client | VPN | [qBittorrent](https://github.com/qbittorrent/qBittorrent) |
| Swarm | BitTorrent DHT search | VPN | [bitmagnet](https://github.com/bitmagnet-io/bitmagnet) |
| Hub | Calendar, files and PDFs on one page | none | own code, with [PDF.js](https://github.com/mozilla/pdf.js) and [xterm.js](https://github.com/xtermjs/xterm.js) |
| Files | File sharing, also WebDAV | none | [copyparty](https://github.com/9001/copyparty) |
| Calendar | CalDAV and CardDAV | none | [Radicale](https://github.com/Kozea/Radicale) |
| AI | Claude Code in a browser terminal | VPN | [Claude Code](https://github.com/anthropics/claude-code), with [xterm.js](https://github.com/xtermjs/xterm.js) |
| Butler | Runs tasks in other rooms for the AI room and holds their keys | none | own code |
| Notify | Push messages to your devices | none | [ntfy](https://github.com/binwiederhier/ntfy) |

Each room's `README.md` says how to open and use it. The Hub's PDF viewer has a keyboard mode inspired by [GNU Emacs](https://www.gnu.org/software/emacs/): mark and point, paging and recentering follow Emacs's keys; no code is copied.

The download rooms ship empty. spielhaus sets up no indexer, tracker, Usenet server, extension store or content source of any kind, and does not connect the stores to the download clients for you. Each room installs the application and sets its login; you add your own sources and connections in that application's settings page. Use them only for material you have the right to access, such as your own media, public-domain works and openly licensed content.

Own code is MIT. The third-party code that is included in this repository keeps its own license next to it: PDF.js with its bundled fonts, CMaps and decoders in `rooms/hub2/www/pdfjs/` (Apache-2.0, modified as `MODIFICATIONS.txt` there describes; the fonts and decoders under the licenses above), xterm.js in `rooms/ai/www/xterm/` and `rooms/hub2/www/xterm/` (MIT), and the VLC equalizer presets in `rooms/vlc/www/player/presets.js` (LGPL-2.1-or-later). `rooms/world/app/language/tokenizer.py`, `lattice.py` and `ipadic.py` are ported from kuromoji.js and through it from [kuromoji](https://github.com/atilika/kuromoji) (Apache-2.0; their LICENSE and NOTICE files are next to them), and the VLC presets' licence text is in `rooms/vlc/www/player/`. The applications the rooms run are pulled as pinned images or handed in at run time and are not part of this repository. The vendored unit pipeline in `rooms/ai/framework/` comes from [one-call-per-unit](https://github.com/SaibotiX/one-call-per-unit), `rooms/world/tools/headless.py` from [headless-call](https://github.com/SaibotiX/headless-call), and the World and KOReader rooms work with the Yomu plugin of [reader-for-japanese](https://github.com/SaibotiX/reader-for-japanese); all three are MIT.

## Requirements

- A machine set up with the [server](https://github.com/SaibotiX/server) platform: Debian, Docker with Docker Compose, Tailscale, the hallway and the `server` command. Its own README lists what it needs. The Anki room's `init.sh` also needs zstd on the server to unpack the Anki build, and several rooms' `init.sh` use `envsubst` from GNU gettext.
- An account at a WireGuard VPN provider that gluetun supports, with two WireGuard configurations (one per tunnel). The provider is set in the server's own settings.
- On your own computer: Bash, Git, jq, and [Docker](https://github.com/moby/moby) with Docker Compose for `bin/spielhaus doctor --static` and `config`; OpenSSH and rsync for handing in the builds of the Anki, KOReader, VLC and World rooms.

## Install

1. Add a line for spielhaus to the server's `config/projects.json`:

   ```json
   {
     "name": "spielhaus",
     "title": "Spielhaus",
     "purpose": "Media server: films, series, music, books and files.",
     "kind": "trusted",
     "folder": ".",
     "state": "inside",
     "prefix": "",
     "doors": ["main", "documents", "notify"],
     "tunnels": { "tunnel": "172.29.1.10", "browser-tunnel": "172.29.1.11" },
     "plain": { "subnet": "172.29.2.0/24", "bridge": "br-sh-plain" },
     "user": "1000:1000",
     "sealed": ["data/library", "data/library/downloads"],
     "slice": true,
     "given": ["SPIELHAUS_HOST=SERVER_HOST", "TS_OPERATOR_LOGIN", "SERVER_PUBLIC_IP"],
     "alert": { "room": "notify", "topic": "spielhaus", "token": "NOTIFY_TOKEN" }
   }
   ```

2. Check the rooms on your computer, then hand the repository to the server as the server's README describes for any project:

   ```sh
   bin/spielhaus doctor --static
   server admit spielhaus                                   # on the server
   git push server@<server>:spielhaus/repo.git main         # from this repository
   server spielhaus pull                                    # on the server
   ```

3. Copy the "Operator inputs" part of `.env.example` to `notes/inputs.env` (ignored by Git), fill in the WireGuard keys, addresses and countries, and hand it in. Then, on the server, generate the rest of `.env` and start the rooms:

   ```sh
   ssh server@<server> 'server spielhaus inputs' < notes/inputs.env
   bin/spielhaus secrets init        # on the server, in ~/spielhaus/live
   bin/spielhaus up
   bin/spielhaus test all
   ```

4. The Anki, KOReader, VLC and World rooms need a build or data that the server never downloads by itself. The section "First start" of each of these rooms' `README.md` says what to fetch and how to hand it in with `rooms/<room>/tools/handin.sh`.

## Usage

On the server, as the server platform's account, in the project's checkout:

```sh
bin/spielhaus status              # containers, health, the VPN exits
bin/spielhaus up <room>           # start or update one room
bin/spielhaus logs <room>         # recent logs
bin/spielhaus test <room>         # PASS / FAIL / SKIP lines
bin/spielhaus relay hop           # move the main tunnel to another VPN exit
bin/spielhaus secrets show        # the logins, without their values
bin/spielhaus help                # every verb
```

Anywhere, without the server:

```sh
bin/spielhaus doctor --static     # check every room against the room contract (tools/contract.sh)
bin/spielhaus config              # check that Docker Compose can read every room's file
bin/spielhaus new <room>          # create a room from tools/template/
bin/spielhaus disable <room>      # or enable: marker files read by the next up
```

Open the rooms at `https://<server name>/<room>/` from a device in your tailnet. Each room's `README.md` covers its login and its own tools. Rooms with their own code have a lint check: `bash rooms/<room>/tools/lint.sh`.

## Configuration

Every setting of the rooms is a variable in `.env.example`, with an explanation next to it. `.env` itself is written on the server by `bin/spielhaus secrets init` and never committed. The values you choose:

| Variable | Default | Meaning |
| --- | --- | --- |
| `TZ` | `UTC` | time zone, given by the server |
| `TUNNEL_WIREGUARD_PRIVATE_KEY`, `TUNNEL_WIREGUARD_ADDRESSES` | empty | WireGuard key and address of the main tunnel |
| `TUNNEL_SERVER_COUNTRIES` | empty | comma-separated VPN exit countries of the main tunnel, as gluetun spells them |
| `BROWSER_WIREGUARD_PRIVATE_KEY`, `BROWSER_WIREGUARD_ADDRESSES`, `BROWSER_SERVER_COUNTRIES` | empty | the same for the second tunnel (manga and swarm rooms) |
| `RELAY_ROTATE_MINUTES`, `RELAY_HOP_TRIES`, `RELAY_FIND` | `60`, `8`, `5` | how often and how far `bin/spielhaus relay` looks for a VPN exit that the tube room's probe accepts |
| `MANGA_EXTENSION_STORES` | empty | optional extension store URLs for the manga room |
| `SWARM_TMDB_API_KEY` | empty | optional [TMDB](https://www.themoviedb.org) key for the swarm room's index |
| `BOOKS_METADATA_PROVIDER`, `BOOKS_METADATA_LANGUAGES` | empty | optional metadata provider and languages for the books room; empty keeps Bindery's defaults |
| `SPIELHAUS_DISK_LOW_GB`, `SPIELHAUS_DISK_OK_GB` | `12`, `20` | free space (GB) on the data disk below which the torrents room stops its downloads, and above which it starts them again |
| `AI_CLAUDE_VERSION`, `AI_CLAUDE_URL`, `AI_CLAUDE_SHA256` | a pinned release | the Claude Code package the AI room fetches and verifies |
| `AI_PYMUPDF_URL`, `AI_PYMUPDF_SHA256` | a pinned release | the optional [PyMuPDF](https://github.com/pymupdf/PyMuPDF) wheel for AI workflows that read PDF pages |

Settings of `bin/spielhaus` and the hand-in scripts (environment variables, all optional):

| Variable | Default | Meaning |
| --- | --- | --- |
| `SERVER_ACCOUNT` | `server` | the server platform's account |
| `SPIELHAUS_LIVE` | `<account home>/spielhaus/live` | the checkout that runs on the server |
| `SERVER_BIN` | `server` on the path, else `<account home>/server/live/bin/server` | the server platform's command |
| `SERVER_STATE` | `<account home>/server/.generated` | the server platform's state folder (its lock) |
| `SPIELHAUS_SSH` | `spielhaus` | the ssh host (an alias in `~/.ssh/config`) that `rooms/*/tools/handin.sh` copy to |
| `SPIELHAUS_LIVE_REMOTE` | `spielhaus/live` | the project's checkout on the server, relative to the server account's home, for `rooms/*/tools/handin.sh` |

Each room's pinned image, port, memory and namespace are in its `room.json` and `compose.yaml`.

## Third-party

| Name | Link | License |
| --- | --- | --- |
| Anki | https://github.com/ankitects/anki | AGPL-3.0-or-later (not included; you hand in the official build); AnkiWeb sync service: Proprietary (terms: https://ankiweb.net/account/terms) |
| Bindery | https://github.com/vavallee/bindery | MIT |
| bitmagnet | https://github.com/bitmagnet-io/bitmagnet | MIT |
| Caddy | https://github.com/caddyserver/caddy | Apache-2.0 |
| Claude (models Opus, Sonnet, Haiku) | https://www.anthropic.com/claude | Proprietary (terms: https://www.anthropic.com/legal/commercial-terms; with a claude.ai login: https://www.anthropic.com/legal/consumer-terms) |
| Claude Code | https://github.com/anthropics/claude-code | Proprietary (terms: https://www.anthropic.com/legal/commercial-terms) |
| copyparty | https://github.com/9001/copyparty | MIT |
| Docker (Engine and Compose) | https://github.com/moby/moby | Apache-2.0 |
| gluetun | https://github.com/qdm12/gluetun | MIT |
| GNU Emacs | https://www.gnu.org/software/emacs/ | GPL-3.0-or-later (the hub PDF viewer's keyboard mode is inspired by its keys; no code is copied) |
| IPADIC | https://github.com/taku910/mecab/tree/master/mecab-ipadic | NAIST-2003 (not included; part of the World room's handed-in data) |
| Jellyfin | https://github.com/jellyfin/jellyfin | GPL-2.0-only |
| JMdict, JMnedict, KANJIDIC2, EDICT, ENAMDICT (EDRDG) | https://www.edrdg.org/edrdg/licence.html | CC-BY-SA-4.0; attribution: these files are the property of the Electronic Dictionary Research and Development Group and are used in conformance with the Group's licence (not included; you supply them) |
| Kavita | https://github.com/Kareadita/Kavita | GPL-3.0-only |
| KOReader | https://github.com/koreader/koreader | AGPL-3.0-only (not included; you hand in the build) |
| kuromoji | https://github.com/atilika/kuromoji | Apache-2.0; tokenizer.py, lattice.py and ipadic.py are ported from kuromoji.js (https://github.com/takuyaa/kuromoji.js, Apache-2.0), itself a port of kuromoji; LICENSE and NOTICE files of both in rooms/world/app/language/ (LICENSE-kuromoji, NOTICE-kuromoji, LICENSE-kuromoji-js, NOTICE-kuromoji-js) |
| Lidarr | https://github.com/Lidarr/Lidarr | GPL-3.0-only |
| MeTube | https://github.com/alexta69/metube | AGPL-3.0-only |
| Navidrome | https://github.com/navidrome/navidrome | GPL-3.0-only |
| ntfy | https://github.com/binwiederhier/ntfy | Apache-2.0 OR GPL-2.0-only |
| PDF.js | https://github.com/mozilla/pdf.js | Apache-2.0 (rooms/hub2/www/pdfjs; modified, see MODIFICATIONS.txt there); bundled parts keep their own licences (see the licence files in rooms/hub2/www/pdfjs/, rooms/hub2/www/pdfjs/web/cmaps/, web/iccs/, web/standard_fonts/ and web/wasm/) |
| PostgreSQL | https://github.com/postgres/postgres | PostgreSQL |
| Prowlarr | https://github.com/Prowlarr/Prowlarr | GPL-3.0-only |
| PyMuPDF | https://github.com/pymupdf/PyMuPDF | AGPL-3.0-only (optional download, not included) |
| qBittorrent | https://github.com/qbittorrent/qBittorrent | GPL-2.0-or-later |
| Radarr | https://github.com/Radarr/Radarr | GPL-3.0-only |
| Radicale | https://github.com/Kozea/Radicale | GPL-3.0-or-later |
| SABnzbd | https://github.com/sabnzbd/sabnzbd | GPL-2.0-or-later |
| Sonarr | https://github.com/Sonarr/Sonarr | GPL-3.0-only |
| SQLite | https://sqlite.org | blessing (public domain; https://sqlite.org/copyright.html) |
| Suwayomi-Server | https://github.com/Suwayomi/Suwayomi-Server | MPL-2.0 |
| Tailscale | https://github.com/tailscale/tailscale | BSD-3-Clause (client); the service: Proprietary (terms: https://tailscale.com/terms) |
| TMDB | https://www.themoviedb.org | Proprietary (terms: https://www.themoviedb.org/api-terms-of-use) |
| VLC | https://github.com/videolan/vlc | GPL-2.0-or-later (not included; the room's bundle is built from Debian packages); the bundled equalizer presets in rooms/vlc/www/player/presets.js are LGPL-2.1-or-later (licence text in rooms/vlc/www/player/LICENSE-presets.txt) |
| WireGuard | https://www.wireguard.com | Specification (https://www.wireguard.com/protocol/) |
| xterm.js (with addon-fit) | https://github.com/xtermjs/xterm.js | MIT (rooms/ai/www/xterm and rooms/hub2/www/xterm) |
| YouTube | https://www.youtube.com | Proprietary (terms: https://www.youtube.com/t/terms) |
| yt-dlp | https://github.com/yt-dlp/yt-dlp | Unlicense |

## AI-generated

Every line of code in this repository, except the third-party components listed above, was generated by AI.

## Disclaimer

This project is not maintained. Issues, pull requests and questions will not be answered, and no updates are planned.
It is provided as is, without warranty of any kind. You use it entirely at your own risk and are solely responsible for how you use it, including compliance with all laws, terms of service and licenses that apply to you. SaibotiX accepts no liability for any damage, loss or legal consequence arising from its use.
Names of third-party projects, products and services are used only to identify them. This project is not affiliated with or endorsed by any of them.

## License

MIT, see [LICENSE](LICENSE). Third-party components keep their own licenses as listed above.
