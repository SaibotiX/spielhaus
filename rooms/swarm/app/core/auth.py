# rooms/swarm/app/core/auth.py — the Swarm room's login, sessions and key
# check.
#
# SWARM_PASSWORD and SWARM_API_KEY come from the environment once at start
# and live only in this object's memory. A session token lives only in the
# browser's cookie `swarm_session` (Path=/swarm); the database keeps its
# SHA-256. A session slides: its cookie is re-issued once a day of use, and
# one unused for 90 days is gone. The password's SHA-256 is remembered, so a
# start with another password (after `secrets rotate swarm`) deletes every
# session. A wrong password pauses one second under one lock across all
# threads. Identity headers are never read: everything in the tunnel's
# namespace (the Manga room's program among it) can reach this port on the
# loopback and could forge them, so who may look is decided by the cookie
# alone.

import datetime
import hashlib
import hmac
import re
import secrets
import threading
import time

from core import store as storemod

COOKIE_NAME = "swarm_session"
MAX_AGE = 90 * 24 * 3600          # the sliding lifetime
REISSUE_AFTER = 24 * 3600         # the cookie is re-sent at most once a day
TOUCH_AFTER = 60                  # last_seen is written at most once a minute
FAILURE_PAUSE = 1.0
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
_COOKIE_ATTRS = "Path=/swarm; HttpOnly; Secure; SameSite=Strict"
_FAILURE_LOCK = threading.Lock()

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS sessions (token_sha256 TEXT PRIMARY KEY,"
    " issued TEXT NOT NULL, last_seen TEXT NOT NULL)",
)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same_secret(given, expected):
    """Constant-time comparison of two strings as UTF-8 bytes."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def cookie_header(token):
    """The Set-Cookie value that (re)issues a session."""
    return "%s=%s; %s; Max-Age=%d" % (COOKIE_NAME, token, _COOKIE_ATTRS, MAX_AGE)


def clearing_cookie_header():
    """The Set-Cookie value that makes the browser forget the session."""
    return "%s=; %s; Max-Age=0" % (COOKIE_NAME, _COOKIE_ATTRS)


def token_from_cookie_header(value):
    """The session token of a Cookie header, or None (a malformed one counts
    as none)."""
    for part in (value or "").split(";"):
        name, sep, token = part.strip().partition("=")
        if sep and name == COOKIE_NAME and _TOKEN_RE.fullmatch(token):
            return token
    return None


def same_origin(headers):
    """The browser says the write comes from a page of this origin."""
    return headers.get("Sec-Fetch-Site", "") == "same-origin"


def login_origin_ok(headers):
    """The login form: refused when the browser says it came from another
    site. A missing header (curl, wire.sh) and `none` (a typed address)
    pass; the room's own form sends `same-origin`."""
    return headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class Session:
    """A valid session found for a request."""

    def __init__(self, token, reissue):
        self.token = token
        self.reissue = reissue


class Auth:
    """The checks. `now` (a function answering an aware datetime) and `pause`
    (the failure's sleep) can be replaced, so a caller can run them off the
    clock."""

    def __init__(self, store, password, api_key, now=_utc_now, pause=time.sleep):
        if not password or not api_key:
            raise ValueError("SWARM_PASSWORD and SWARM_API_KEY must not be empty")
        store.ensure(SCHEMA)
        self._store = store
        self._password = password
        self._api_key = api_key
        self.now = now
        self.pause = pause

    def forget_sessions_if_rotated(self):
        """Delete every session when the password is not the one the
        database remembers, and remember the new one."""
        current = sha256_text(self._password)
        row = self._store.one("SELECT value FROM meta WHERE key = 'password_sha256'")
        if row is not None and row["value"] == current:
            return
        with self._store.tx() as tx:
            tx.execute("DELETE FROM sessions")
            tx.execute("INSERT INTO meta (key, value) VALUES ('password_sha256', ?)"
                       " ON CONFLICT (key) DO UPDATE SET value = excluded.value", (current,))

    def login(self, password, headers):
        """A new session's token for the right password, else None after the
        pause (taken one at a time across all threads)."""
        if not login_origin_ok(headers):
            return None
        if not (isinstance(password, str) and same_secret(password, self._password)):
            with _FAILURE_LOCK:
                self.pause(FAILURE_PAUSE)
            return None
        self.prune()
        token = secrets.token_urlsafe(32)
        stamp = storemod.utc_text(self.now())
        with self._store.tx() as tx:
            tx.execute("INSERT INTO sessions (token_sha256, issued, last_seen) VALUES (?, ?, ?)",
                       (sha256_text(token), stamp, stamp))
        return token

    def logout(self, token):
        with self._store.tx() as tx:
            tx.execute("DELETE FROM sessions WHERE token_sha256 = ?", (sha256_text(token),))

    def check_bearer(self, header):
        """`Authorization: Bearer <SWARM_API_KEY>`, compared in constant time."""
        scheme, _, given = (header or "").partition(" ")
        return scheme.lower() == "bearer" and same_secret(given.strip(), self._api_key)

    def session_from_headers(self, headers):
        """The Session of the request's cookie, or None for a missing,
        malformed, unknown or expired one."""
        token = token_from_cookie_header(headers.get("Cookie", ""))
        if token is None:
            return None
        key = sha256_text(token)
        row = self._store.one("SELECT issued, last_seen FROM sessions WHERE token_sha256 = ?",
                              (key,))
        if row is None:
            return None
        now = self.now()
        idle = (now - storemod.parse_utc_text(row["last_seen"])).total_seconds()
        if idle > MAX_AGE:
            self.logout(token)
            return None
        reissue = (now - storemod.parse_utc_text(row["issued"])).total_seconds() >= REISSUE_AFTER
        if reissue or idle >= TOUCH_AFTER:
            stamp = storemod.utc_text(now)
            with self._store.tx() as tx:
                tx.execute("UPDATE sessions SET last_seen = ?, issued = CASE WHEN ? THEN ? ELSE"
                           " issued END WHERE token_sha256 = ?", (stamp, reissue, stamp, key))
        return Session(token, reissue)

    def prune(self):
        """Delete the sessions unused for longer than MAX_AGE."""
        cutoff = storemod.utc_text(self.now() - datetime.timedelta(seconds=MAX_AGE))
        with self._store.tx() as tx:
            tx.execute("DELETE FROM sessions WHERE last_seen < ?", (cutoff,))
