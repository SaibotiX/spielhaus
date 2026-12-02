# rooms/world/app/core/sockets.py — an HTTP call over a socket file instead
# of the network. The room has no connection into another room; where one
# lets it in, that room listens on a socket file in a folder this room
# mounts read-only. This is the caller's side, shared by every such door.

import http.client
import socket

PROBE_TIMEOUT = 2            # seconds to find out whether anybody listens


class Connection(http.client.HTTPConnection):
    """One HTTP request and its answer over the socket file `path`."""

    def __init__(self, path, timeout):
        super().__init__("door", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def listening(path):
    """Does anybody listen on the socket file? One connection, opened and
    closed again: a file nobody listens on is what a room that stopped
    leaves behind."""
    if not path:
        return False
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(PROBE_TIMEOUT)
    try:
        probe.connect(path)
    except OSError:
        return False
    finally:
        probe.close()
    return True
