# rooms/ai/app/fetch — the room's pinned downloads: Claude Code (the npm
# package of one pinned version) and the optional PDF helper (one pinned
# PyMuPDF wheel). The room fetches them itself through the tunnel, checks
# the SHA-256 against the pin before anything is unpacked, and unpacks with
# every path checked (pinned, unpack, installs; the Settings tab's POST
# /ai/api/fetch is in core/settingspage.py).
