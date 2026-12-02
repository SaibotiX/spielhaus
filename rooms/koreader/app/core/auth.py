# rooms/koreader/app/core/auth.py — the KOReader room's login, sessions and
# key check (the AI room's auth.py is the shape, copied, never imported).
#
# KOREADER_PASSWORD and KOREADER_API_KEY come from the environment once at
# start and live only in this object's memory. A session token lives only in
# the browser's cookie `koreader_session` (Path=/koreader); room.db keeps
# its SHA-256. The sessions' `created` column holds the time the cookie was
# last sent: the cookie is re-issued once a day, so the browser's copy
# slides with use, and a session unused for 90 days is gone. The password's
# SHA-256 sits in meta under `password_sha256`; when it differs at start
# (after `secrets rotate koreader`) every session is deleted. A wrong
# password pauses one second under one lock across all threads. Identity
# headers are never read: who may look at KOReader's screen and touch it is
# decided by the cookie alone.

import datetime
import hashlib
import hmac
import re
import secrets
import threading
import time

from core import store as storemod

COOKIE_NAME = "koreader_session"
MAX_AGE = 90 * 24 * 3600          # 7776000 seconds: the sliding lifetime
REISSUE_AFTER = 24 * 3600         # the cookie is re-sent at most once a day
TOUCH_AFTER = 60                  # last_seen is written at most once a minute
FAILURE_PAUSE = 1.0
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
_COOKIE_ATTRS = "Path=/koreader; HttpOnly; Secure; SameSite=Strict"

_FAILURE_LOCK = threading.Lock()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same_secret(given, expected):
    """Constant-time comparison of two strings as UTF-8 bytes."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def cookie_header(token):
    """The Set-Cookie value that (re)issues a session."""
    return "%s=%s; %s; Max-Age=%d" % (COOKIE_NAME, token, _COOKIE_ATTRS,
                                      MAX_AGE)


def clearing_cookie_header():
    """The Set-Cookie value that makes the browser forget the session."""
    return "%s=; %s; Max-Age=0" % (COOKIE_NAME, _COOKIE_ATTRS)


def token_from_cookie_header(value):
    """The koreader_session token of a Cookie header, or None (a malformed
    one counts as none)."""
    if not value:
        return None
    for part in value.split(";"):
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
    value = headers.get("Sec-Fetch-Site")
    return value is None or value in ("same-origin", "none")


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class Session:
    """A valid session found for a request."""

    def __init__(self, token, reissue):
        self.token = token
        self.reissue = reissue


class Auth:
    """The checks. `now` (a function answering an aware datetime) and
    `pause` (the failure's sleep) can be replaced, which keeps a test off
    the clock."""

    pause = time.sleep

    def __init__(self, store, password, api_key, now=None):
        if not password or not api_key:
            raise ValueError("KOREADER_PASSWORD and KOREADER_API_KEY must not be empty")
        self._store = store
        self._password = password
        self._api_key = api_key
        self.now = now or _utc_now

    def _pause(self, seconds):
        pause = self.__dict__.get("pause") or type(self).pause
        with _FAILURE_LOCK:
            pause(seconds)

    # --- the password ------------------------------------------------------

    def check_password(self, given):
        return isinstance(given, str) and same_secret(given, self._password)

    def forget_sessions_if_rotated(self):
        """When the stored SHA-256 of KOREADER_PASSWORD differs from the
        current one, delete every session and store the new one. Returns the
        number of sessions deleted."""
        current = sha256_text(self._password)
        if self._store.meta("password_sha256") == current:
            return 0
        deleted = self._store.sessions_clear()
        self._store.set_meta("password_sha256", current)
        return deleted

    def login(self, password, headers):
        """A new session's token for the right password, else None after
        the one-second pause (taken one at a time across all threads)."""
        if not login_origin_ok(headers):
            return None
        if not self.check_password(password):
            self._pause(FAILURE_PAUSE)
            return None
        self.prune()
        token = secrets.token_urlsafe(32)
        self._store.session_insert(sha256_text(token),
                                   storemod.utc_now_text(self.now()))
        return token

    def logout(self, token):
        if token:
            self._store.session_delete(sha256_text(token))

    # --- the API key -------------------------------------------------------

    def check_bearer(self, header):
        """`Authorization: Bearer <KOREADER_API_KEY>`, compared in constant
        time."""
        if not header:
            return False
        scheme, _, given = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        return same_secret(given.strip(), self._api_key)

    # --- sessions ----------------------------------------------------------

    def session_from_headers(self, headers):
        """The Session of the request's cookie, or None for a missing,
        malformed, unknown or expired one. Slides last_seen at most once a
        minute and says whether the cookie is due to be re-issued."""
        token = token_from_cookie_header(headers.get("Cookie", ""))
        if token is None:
            return None
        key = sha256_text(token)
        row = self._store.session_get(key)
        if row is None:
            return None
        now = self.now()
        try:
            last_seen = storemod.parse_utc_text(row["last_seen"])
            issued = storemod.parse_utc_text(row["created"])
        except ValueError:
            self._store.session_delete(key)
            return None
        idle = (now - last_seen).total_seconds()
        if idle > MAX_AGE:
            self._store.session_delete(key)
            return None
        reissue = (now - issued).total_seconds() >= REISSUE_AFTER
        if reissue or idle >= TOUCH_AFTER:
            self._store.session_touch(key, storemod.utc_now_text(now),
                                      reissued=reissue)
        return Session(token, reissue)

    def prune(self):
        """Delete the sessions unused for longer than MAX_AGE (at start, at
        every login and in the hourly sweep); returns the count."""
        cutoff = self.now() - datetime.timedelta(seconds=MAX_AGE)
        return self._store.sessions_prune(storemod.utc_now_text(cutoff))
