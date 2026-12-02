# rooms/ai/app/fetch/pinned.py — one download into a part file, hashed while
# it streams. Transport: a plain socket connect to the URL's host with a
# 20 s timeout first (the connect check), then urllib.request.urlopen with a
# 120 s timeout between chunks, redirects followed by urllib's opener. The
# part file is created with O_EXCL (never through a link left in its place)
# and the transfer stops when it grows beyond `max_bytes`. The caller
# compares the digest with the pin and removes the part on every path that
# is not a success.

import hashlib
import os
import socket
import urllib.parse
import urllib.request

CHUNK = 1024 * 1024
CONNECT_TIMEOUT = 20
READ_TIMEOUT = 120
USER_AGENT = "spielhaus-ai"


class TooLarge(Exception):
    """The download grew beyond its limit."""


def remove(path):
    """Delete a file, quietly when it is already gone."""
    try:
        os.remove(path)
    except OSError:
        pass


def download(url, part, progress, max_bytes):
    """Stream `url` into `part`; returns (hex digest, bytes). `progress` is
    called with keyword arguments bytes= and total=."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    with socket.create_connection((host, port), timeout=CONNECT_TIMEOUT):
        pass
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    count = 0
    handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600)
    with os.fdopen(handle, "wb") as out:
        with urllib.request.urlopen(request, timeout=READ_TIMEOUT) as resp:
            length = resp.headers.get("Content-Length")
            try:
                total = int(length) if length else 0
            except ValueError:
                total = 0
            if total > max_bytes:
                raise TooLarge()
            progress(bytes=0, total=total)
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                count += len(chunk)
                if count > max_bytes:
                    raise TooLarge()
                out.write(chunk)
                digest.update(chunk)
                progress(bytes=count, total=total)
    return digest.hexdigest(), count


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()
