# rooms/hub2/app/core/backlink.py — the return address a hub form carries:
# accepted only when it is a path under /hub/ with no scheme, no //, no
# backslash, no control character, no dot segment, no encoded slash, dot
# or backslash, and at most 500 characters; anything else gives the
# page's default, the Week. So no answer ever sends the browser elsewhere.

import re

DEFAULT = "/hub/week"
_BACK_RE = re.compile(r"/hub/[A-Za-z0-9/_.~?=&%-]*")


def safe_back(text, default=DEFAULT):
    """`text` when it passes the allow-list above, else `default`."""
    if not isinstance(text, str) or len(text) > 500 or \
            not _BACK_RE.fullmatch(text):
        return default
    lower = text.lower()
    path = text.split("?", 1)[0]
    if "//" in text or "://" in text or any(
            bad in lower for bad in ("%2e", "%2f", "%5c", "%00")) or \
            any(part in (".", "..") for part in path.split("/")):
        return default
    return text
