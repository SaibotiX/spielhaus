# rooms/butler/app/core/creds.py — the guard against a second wrong login.
#
# Several rooms punish wrong passwords: the torrent client bans an address
# for an hour after five, the watch room disables its one user, the read
# room locks the account, the files room bans for a day. The butler's
# passwords come from its environment, and after `secrets rotate <room>`
# they are stale until `up butler` recreates it. So a password a room has
# refused once is never tried again: its fingerprint (SHA-256 over a random
# salt, the room's name and the values) is kept in <state>/refused.json,
# and a login whose fingerprint is on file is refused by the butler itself,
# without a request. A new value has a new fingerprint and is tried once.
# The file holds no secret: the values are long random strings, the salt is
# made here. When the state folder cannot be written the guard still works
# until the next restart. Nothing here logs a value.

import hashlib
import json
import os
import secrets
import threading

FILE_NAME = "refused.json"


class Guard:
    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, FILE_NAME) if state_dir else None
        self._lock = threading.Lock()
        self._salt, self._rooms = self._load()

    def _load(self):
        if self.path:
            try:
                with open(self.path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
                salt, rooms = data.get("salt"), data.get("rooms")
                if (isinstance(salt, str) and len(salt) == 64
                        and isinstance(rooms, dict)):
                    return salt, {name: mark for name, mark in rooms.items()
                                  if isinstance(name, str)
                                  and isinstance(mark, str)}
            except (OSError, ValueError, AttributeError):
                pass
        return secrets.token_hex(32), {}

    def _save(self):
        if not self.path:
            return
        tmp = "%s.%s.new" % (self.path, secrets.token_hex(6))
        try:
            handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_NOFOLLOW, 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump({"salt": self._salt, "rooms": self._rooms}, out,
                          sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _mark(self, room, values):
        digest = hashlib.sha256()
        for part in (self._salt, room) + tuple(values):
            data = part.encode("utf-8")
            digest.update(len(data).to_bytes(4, "big") + data)
        return digest.hexdigest()

    def blocked(self, room, *values):
        """True when exactly these values were refused by `room` before."""
        with self._lock:
            return self._rooms.get(room) == self._mark(room, values)

    def refused(self, room, *values):
        """Remember that `room` refused these values."""
        with self._lock:
            self._rooms[room] = self._mark(room, values)
            self._save()

    def accepted(self, room):
        """A login worked: forget an older refusal of this room."""
        with self._lock:
            if self._rooms.pop(room, None) is not None:
                self._save()

    def rooms(self):
        with self._lock:
            return sorted(self._rooms)
