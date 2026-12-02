# rooms/butler/app/core/client.py — one room as an errand sees it: a Client
# that adds the room's key or login to a request, turns every way a room
# can fail into a Refused with one plain sentence, and never lets a secret
# into a URL, a sentence or a log.
#
# Three kinds of login. KeyHeader: a fixed header from the environment (the
# stores' X-Api-Key, a bearer token). Basic: user and password with every
# request. Login: a token the room hands out for a user and password; the
# room module gives sign_in() and put(). Basic and Login ask the guard
# (core/creds.py) first, so a password a room refused once is not sent a
# second time; a Login signs in again once when the room stops accepting
# its token. A room's own error text is passed on only for 4xx
# answers, cleaned and cut to one line (an errand that knows a room's 5xx
# answer reads it itself: rooms/indexersgrab.py); a login's answer is never
# passed on. An answer longer than the butler can take in is the refusal
# "too_big" (core/reach.py: CAP).

import base64
import json
import threading
import urllib.parse

from core import fence, reach, shape
from core.opkit import Refused

OK = (200, 201, 202, 204)

SENTENCES = {
    "no_link": "The butler's way into the VPN tunnel is closed right now "
               "(the relay beside the AI room does not answer). It comes "
               "back by itself within minutes; on the server "
               "`bin/spielhaus up ai` opens it again.",
    "asleep": "The manga room is asleep. It is woken on the server with "
              "`bin/spielhaus wake manga`.",
    "down": "The %s room does not answer right now; it may be restarting. "
            "One more try in a minute is worth it; if it still does not "
            "answer, tell the user.",
    "timeout": "The %s room did not answer in time. One more try is worth "
               "it; if that fails too, tell the user.",
    "refused_key": "The %s room does not accept the butler's key or "
                   "password (it was probably changed). On the server "
                   "`bin/spielhaus up butler` hands the butler the new one.",
    "not_set_up": "The butler has no key for the %s room (its value in "
                  ".env is empty), so it cannot go there.",
    "bad_answer": "The %s room answered something the butler does not "
                  "understand.",
    "too_big": "The %s room's answer to this is longer than the butler can "
               "take in: the errand asked it for a list that is too long to "
               "read whole. Reading it changed nothing. Ask for a smaller part when "
               "the errand has a way to (one season, one album); when it "
               "has none, this errand cannot do it for a list this long: "
               "note it in the scratchpad and tell the user (the butler "
               "would need more memory for it).",
}
STATUS = {"no_link": 503, "asleep": 503, "down": 503, "timeout": 504,
          "refused_key": 502, "not_set_up": 503, "bad_answer": 502,
          "too_big": 502}


def refusal(kind, room_name):
    sentence = SENTENCES[kind]
    if "%s" in sentence:
        sentence = sentence % room_name
    return Refused(kind, sentence, STATUS[kind])


class WrongLogin(Exception):
    """The room said the user or password is wrong."""


class KeyHeader:
    """A fixed header holding a value of the environment (after `prefix`,
    for example "Bearer ")."""

    def __init__(self, header, secret, prefix=""):
        self.header = header
        self.prefix = prefix
        self.secrets = (secret,)

    def apply(self, client, headers):
        headers[self.header] = self.prefix + client.secret(self.secrets[0])

    def renew(self, client):
        return False


class Basic:
    """HTTP Basic login from two values of the environment, sent with
    every request. The guard is asked first; when the room denies the
    request (or the room module finds the login was not taken and calls
    wrong()), the values are remembered as refused and never sent again."""

    def __init__(self, user, password):
        self.secrets = (user, password)

    def _values(self, client):
        return tuple(client.secret(name) for name in self.secrets)

    def apply(self, client, headers):
        values = self._values(client)
        if client.app.guard.blocked(client.room.name, *values):
            raise refusal("refused_key", client.room.name)
        pair = ("%s:%s" % values).encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(pair).decode("ascii")

    def wrong(self, client):
        """The room did not take the login: remember it; the refusal."""
        client.app.guard.refused(client.room.name, *self._values(client))
        return refusal("refused_key", client.room.name)

    def renew(self, client):
        self.wrong(client)
        return False


class Login:
    """A token from a login with the values named in `secrets`. A room
    module subclasses it: sign_in(client, *values) returns the token or
    raises WrongLogin (use client.raw there, never client.request), and
    put(headers, token) adds it to a request."""

    secrets = ()

    def __init__(self):
        self._lock = threading.Lock()
        self._token = None

    def sign_in(self, client, *values):
        raise NotImplementedError

    def put(self, headers, token):
        raise NotImplementedError

    def token(self, client):
        with self._lock:
            if self._token is None:
                values = tuple(client.secret(name) for name in self.secrets)
                guard, name = client.app.guard, client.room.name
                if guard.blocked(name, *values):
                    raise refusal("refused_key", name)
                try:
                    self._token = self.sign_in(client, *values)
                except WrongLogin:
                    guard.refused(name, *values)
                    raise refusal("refused_key", name) from None
                guard.accepted(name)
            return self._token

    def apply(self, client, headers):
        self.put(headers, self.token(client))

    def renew(self, client):
        """The room refused the token: forget it; True when there was one,
        so the request is tried once more with a fresh login."""
        with self._lock:
            had, self._token = self._token is not None, None
        return had


def detail(answer):
    """One line of a room's own error text, or ""."""
    try:
        value = answer.json()
    except reach.BadAnswer:
        return ""
    if isinstance(value, list) and value:
        value = value[0]
    if not isinstance(value, dict):
        return ""
    for key in ("errorMessage", "message", "error", "msg", "title"):
        text = value.get(key)
        if isinstance(text, str) and text.strip():
            # a room's own words can carry an address, a key or a folder
            return fence.said(text, 200) or ""
    return ""


class Client:
    """The requests of one room."""

    def __init__(self, app, name, auth=None, denied=(401,)):
        self.app = app
        self.room = app.rooms[name]
        self.auth = auth
        self.denied = tuple(denied)

    def secret(self, name):
        value = self.app.secrets.get(name, "")
        if not value:
            raise refusal("not_set_up", self.room.name)
        return value

    def raw(self, method, path, params=None, headers=None, body=None,
            timeout=30.0):
        """One request without the room's login; the Answer whatever its
        status. Transport failures become refusals."""
        try:
            return reach.call(self.room, method, reach.with_query(path, params),
                              headers=headers, body=body, timeout=timeout)
        except reach.Unreachable as error:
            raise refusal(error.kind, self.room.name) from None
        except reach.TooBig:
            raise refusal("too_big", self.room.name) from None
        except reach.BadAnswer:
            raise refusal("bad_answer", self.room.name) from None

    def request(self, method, path, params=None, data=None, form=None,
                headers=None, timeout=30.0, also=()):
        """One request with the room's login. `data` is sent as JSON,
        `form` as a form body. An answer whose status is neither OK nor in
        `also` is a refusal."""
        body = None
        sent = dict(headers or {})
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            sent["Content-Type"] = "application/json"
        elif form is not None:
            body = urllib.parse.urlencode(form, doseq=True).encode("utf-8")
            sent["Content-Type"] = "application/x-www-form-urlencoded"
        elif method in ("POST", "PUT"):
            body = b""
        for attempt in (1, 2):
            if self.auth is not None:
                self.auth.apply(self, sent)
            answer = self.raw(method, path, params, sent, body, timeout)
            if answer.status in self.denied and answer.status not in also:
                if attempt == 1 and self.auth is not None and self.auth.renew(self):
                    continue
                raise refusal("refused_key", self.room.name)
            break
        if answer.status in OK or answer.status in also:
            return answer
        said = detail(answer) if 400 <= answer.status < 500 else ""
        sentence = "The %s room answered HTTP %d to that" % (self.room.name,
                                                              answer.status)
        raise Refused("room_refused", sentence + (": " + said if said else "."),
                      502)

    def value(self, answer):
        """The JSON value of an answer; a refusal when it is none."""
        try:
            return answer.json()
        except reach.BadAnswer:
            raise refusal("bad_answer", self.room.name) from None

    def get(self, path, params=None, timeout=30.0, also=()):
        """GET and parse; with `also`, (status, value) is not returned: use
        request() when the status matters."""
        return self.value(self.request("GET", path, params, timeout=timeout,
                                       also=also))

    def post(self, path, data=None, params=None, form=None, timeout=30.0):
        answer = self.request("POST", path, params, data=data, form=form,
                              timeout=timeout)
        return self.value(answer) if answer.body.strip() else None

    def put(self, path, data=None, params=None, timeout=30.0):
        answer = self.request("PUT", path, params, data=data, timeout=timeout)
        return self.value(answer) if answer.body.strip() else None

    def delete(self, path, params=None, timeout=30.0, also=()):
        return self.request("DELETE", path, params, timeout=timeout, also=also)


def as_list(value):
    """`value` when it is a list of dicts (other items dropped), else []."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def as_dict(value):
    return value if isinstance(value, dict) else {}
