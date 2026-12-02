# rooms/world/app/radio/butler.py — the radio's way to the butler, for music
# the house lacks: the butler's errands, spoken over a socket file.
#
# The butler holds the Music room's key and runs errands there; this room
# holds no key and has no connection to either. The bridge is a socket file
# in a folder of the butler's that this room mounts read-only, and what
# answers on it is the butler's to decide: three errands of its Music room
# and nothing else (look an album up, want it, see where it stands). The
# radio can so have an album fetched; it can stop, change or delete nothing.
# When nobody listens on the socket, music simply cannot be fetched and the
# radio plays what the house has.
#
# An errand is {"op", "args"} in and {"ok": true, "result": {...}} out; a
# refusal is {"ok": false, "error": code, ...}. Nothing of an errand or its
# answer is logged here.

import http.client
import json

from core import sockets

TIMEOUT = 150                # seconds for one errand: wanting an album can take a minute
MAX_ANSWER = 1024 * 1024     # bytes of one answer


class Unavailable(Exception):
    """The errand was not run. `code` says why: no_door (the socket is not
    there), unreachable (nobody answers on it), or the butler's own code of
    a refusal (radio_budget: it takes no more wishes for now; anything else)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Butler:
    def __init__(self, socket_path):
        self._path = socket_path

    def there(self):
        """Does the butler listen on the socket file?"""
        return sockets.listening(self._path)

    def call(self, op, args):
        """Run one errand; its result (a dict)."""
        if not self._path:
            raise Unavailable("no_door")
        body = json.dumps({"op": op, "args": args}, ensure_ascii=False).encode("utf-8")
        connection = sockets.Connection(self._path, TIMEOUT)
        try:
            connection.request("POST", "/call", body=body,
                               headers={"Content-Type": "application/json"})
            answer = connection.getresponse()
            data = answer.read(MAX_ANSWER + 1)
        except FileNotFoundError:
            raise Unavailable("no_door")
        except (OSError, http.client.HTTPException):
            raise Unavailable("unreachable")
        finally:
            connection.close()
        try:
            value = json.loads(data.decode("utf-8")) if len(data) <= MAX_ANSWER else None
        except (UnicodeDecodeError, ValueError):
            value = None
        if not isinstance(value, dict):
            raise Unavailable("unreachable")
        if value.get("ok") is not True or not isinstance(value.get("result"), dict):
            code = value.get("error")
            raise Unavailable(code if isinstance(code, str) and code else "refused")
        return value["result"]
