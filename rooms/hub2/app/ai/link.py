# rooms/hub2/app/ai/link.py — the hub's client for the AI room's socket
# <HUB_LINK>/ai.sock: one HTTP/1.0 request per connection over AF_UNIX,
# short timeouts, an answer of at most 2 MB.
#
# call(app, method, path, value=None) -> (status, parsed JSON or None).
# Every way the AI room cannot be reached (no link directory, no socket,
# refused, timed out, a broken answer) raises NoLink, which the routes
# turn into 503 no_link; nothing here ever raises anything else into a
# page. Requests on this socket are trusted by the AI room, so the hub
# sends only bodies it built itself. open_socket() gives the connected
# socket to the WebSocket proxy. Nothing is logged here.

import json
import os
import socket
import stat

SOCKET_NAME = "ai.sock"
CONNECT_TIMEOUT = 3.0
READ_TIMEOUT = 15.0
ANSWER_MAX = 2 * 1024 * 1024
HEAD_MAX = 16 * 1024


class NoLink(Exception):
    """The AI room cannot be reached through the link."""


def socket_path(app):
    """<link dir>/ai.sock when the link directory is a real directory,
    else None."""
    directory = getattr(app, "link_dir", "") or ""
    if not directory:
        return None
    try:
        if not stat.S_ISDIR(os.lstat(directory).st_mode):
            return None
    except OSError:
        return None
    return os.path.join(directory, SOCKET_NAME)


def open_socket(app, timeout=CONNECT_TIMEOUT):
    """A socket connected to ai.sock; NoLink otherwise."""
    path = socket_path(app)
    if path is None:
        raise NoLink()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect(path)
    except OSError:
        sock.close()
        raise NoLink() from None
    return sock


def _request_bytes(method, path, body):
    head = ["%s %s HTTP/1.0" % (method, path), "Host: link",
            "Accept: application/json", "Connection: close"]
    if body is not None:
        head += ["Content-Type: application/json",
                 "Content-Length: %d" % len(body)]
    return ("\r\n".join(head) + "\r\n\r\n").encode("ascii") + (body or b"")


def split_answer(data):
    """(status, headers dict lower-cased, body) of a whole HTTP answer;
    NoLink when it is not one."""
    head, sep, body = data.partition(b"\r\n\r\n")
    if not sep or len(head) > HEAD_MAX:
        raise NoLink()
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/") or \
            not parts[1].isdigit() or len(parts[1]) != 3:
        raise NoLink()
    headers = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        if colon:
            headers[name.strip().lower()] = value.strip()
    return int(parts[1]), headers, body


def call(app, method, path, value=None, timeout=READ_TIMEOUT):
    """One request to the AI room; (status, JSON value or None)."""
    body = None if value is None else json.dumps(
        value, ensure_ascii=True).encode("ascii")
    sock = open_socket(app)
    try:
        sock.settimeout(timeout)
        sock.sendall(_request_bytes(method, path, body))
        chunks, size = [], 0
        while True:
            block = sock.recv(65536)
            if not block:
                break
            size += len(block)
            if size > ANSWER_MAX:
                raise NoLink()
            chunks.append(block)
    except OSError:
        raise NoLink() from None
    finally:
        sock.close()
    status, _headers, data = split_answer(b"".join(chunks))
    try:
        parsed = json.loads(data.decode("utf-8")) if data else None
    except (UnicodeDecodeError, ValueError, RecursionError):
        parsed = None
    return status, parsed
