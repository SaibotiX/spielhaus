# rooms/world/app/ai/door.py — the World room's one way to Claude: the AI
# room's job API (post a job, ask after it, cancel it), spoken over a socket
# file instead of the network.
#
# The room lives on the plain network: no route to the internet, and no
# connection into the VPN tunnel where the AI room is. A socket file in a
# folder both rooms mount is the only bridge, and what answers on it is the
# AI room's to decide (its job API and nothing else). This room holds no
# key. When nobody listens on the socket, the AI is simply not available and
# the game uses the player's book.
#
# A job is one Claude call without tools: {"kind", "system", "prompt",
# "schema", "model", "effort"} in, a state and at the end "data" (the
# answer in the schema's shape) out.

import http.client
import json

from core import sockets

TIMEOUT = 10                 # seconds for one call to the door
MAX_ANSWER = 1024 * 1024     # bytes of one answer


class Unavailable(Exception):
    """The AI cannot be asked right now. `code` says why: no_door (the
    socket is not there), unreachable (nobody answers on it), busy (the AI
    room's queue is full) or refused (it answered with a refusal)."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Door:
    def __init__(self, socket_path):
        self._path = socket_path

    def there(self):
        """Does the AI room listen on the socket file?"""
        return sockets.listening(self._path)

    def _call(self, method, target, body=None):
        if not self._path:
            raise Unavailable("no_door")
        headers = {}
        if body is not None:
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = sockets.Connection(self._path, TIMEOUT)
        try:
            connection.request(method, target, body=body, headers=headers)
            answer = connection.getresponse()
            data = answer.read(MAX_ANSWER + 1)
        except FileNotFoundError:
            raise Unavailable("no_door")
        except (OSError, http.client.HTTPException):
            raise Unavailable("unreachable")
        finally:
            connection.close()
        if answer.status == 429:
            raise Unavailable("busy")
        try:
            value = json.loads(data.decode("utf-8")) if len(data) <= MAX_ANSWER else None
        except (UnicodeDecodeError, ValueError):
            value = None
        if answer.status >= 400 or not isinstance(value, dict):
            raise Unavailable("refused")
        return value

    def post(self, job):
        """Queue a job; answers its id."""
        answer = self._call("POST", "/ai/api/jobs", job)
        if not isinstance(answer.get("id"), str):
            raise Unavailable("refused")
        return answer["id"]

    def get(self, job_id):
        """The job as it stands: {"state": queued|running|done|failed|
        refused, "data"?, "error_code"?}."""
        return self._call("GET", "/ai/api/jobs/" + job_id)

    def cancel(self, job_id):
        self._call("DELETE", "/ai/api/jobs/" + job_id)
