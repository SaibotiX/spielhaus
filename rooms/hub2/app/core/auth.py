# rooms/hub2/app/core/auth.py — the hub's login, sessions and key checks.
#
# The password and the API key come from the environment once at start and
# live only in this object's memory. A session token lives only in the
# browser's cookie; the database keeps its SHA-256. Identity headers such
# as Remote-User or Tailscale-* are never read here or anywhere else in the
# hub: a request is authenticated by the cookie or the key, nothing else.

import datetime
import hashlib
import hmac
import re
import secrets
import threading
import time

from core import db

COOKIE_NAME = "hub_session"
MAX_AGE = 90 * 24 * 3600          # 7776000 seconds: the sliding lifetime
REISSUE_AFTER = 24 * 3600         # the cookie is re-sent at most once a day
TOUCH_AFTER = 60                  # last_seen is written at most once a minute
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
# The URL base stays /hub (the PDF viewer bundle has it fixed).
_COOKIE_ATTRS = "Path=/hub; HttpOnly; Secure; SameSite=Strict"


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def same_secret(given, expected):
    """Constant-time comparison of two strings (compared as UTF-8 bytes,
    because compare_digest refuses non-ASCII str)."""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def cookie_header(token):
    """The Set-Cookie value that (re)issues a session."""
    return "%s=%s; %s; Max-Age=%d" % (COOKIE_NAME, token, _COOKIE_ATTRS,
                                      MAX_AGE)


def clearing_cookie_header():
    """The Set-Cookie value that makes the browser forget the session."""
    return "%s=; %s; Max-Age=0" % (COOKIE_NAME, _COOKIE_ATTRS)


def token_from_cookie_header(value):
    """The hub_session token in a Cookie header, or None."""
    if not value:
        return None
    for part in value.split(";"):
        name, sep, token = part.strip().partition("=")
        if sep and name == COOKIE_NAME and _TOKEN_RE.fullmatch(token):
            return token
    return None


def same_origin(headers):
    """The browser says the write comes from a hub page."""
    return headers.get("Sec-Fetch-Site", "") == "same-origin"


def login_origin_ok(headers):
    """The login form: refused when the browser says it was sent from
    another site. A missing header (curl, wire.sh) and `none` (typed
    address, bookmark) pass; the hub's own form sends `same-origin`."""
    value = headers.get("Sec-Fetch-Site")
    return value is None or value in ("same-origin", "none")


_FAILURE_LOCK = threading.Lock()


def failure_pause(seconds):
    """The pause after a wrong password, taken one at a time across all
    threads, so parallel guesses queue behind each other (at most one
    wrong guess a second however many connections are open)."""
    with _FAILURE_LOCK:
        time.sleep(seconds)


class Session:
    """A valid session found for a request."""

    def __init__(self, token, reissue):
        self.token = token
        self.reissue = reissue


class Auth:
    """The checks; `now` (a callable) replaces the clock when given."""

    def __init__(self, database, password, api_key, now=None):
        if not password or not api_key:
            raise ValueError("the password and the API key must not be empty")
        self._db = database
        self._password = password
        self._api_key = api_key
        self._now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))

    # --- the password ----------------------------------------------------

    def check_password(self, given):
        return isinstance(given, str) and same_secret(given, self._password)

    def check_form_password(self, form):
        """The deletes behind the password carry it in field `password`;
        True when it is right."""
        values = form.get("password") or [""]
        return self.check_password(values[0])

    def sync_password_hash(self):
        """Compare the stored SHA-256 of the password with the current
        one; when it differs, delete every session. Returns the number of
        sessions deleted."""
        current = sha256_text(self._password)
        with self._db.write() as tx:
            row = tx.execute("SELECT value FROM meta WHERE key = "
                             "'password_sha256'").fetchone()
            if row is not None and row["value"] == current:
                return 0
            deleted = tx.execute("DELETE FROM sessions").rowcount
            tx.execute("INSERT INTO meta (key, value) VALUES "
                       "('password_sha256', ?) ON CONFLICT (key) DO UPDATE "
                       "SET value = excluded.value", (current,))
        self._db.checkpoint()
        return deleted

    # --- the API key -----------------------------------------------------

    def check_bearer(self, header_value):
        """`Authorization: Bearer <HUB2_API_KEY>`."""
        if not header_value:
            return False
        scheme, _, given = header_value.partition(" ")
        if scheme.lower() != "bearer":
            return False
        return same_secret(given.strip(), self._api_key)

    # --- sessions --------------------------------------------------------

    def create_session(self):
        """A new session; returns the token for the cookie."""
        token = secrets.token_urlsafe(32)
        now = db.utc_now_text(self._now())
        self.prune()
        with self._db.write() as tx:
            tx.execute("INSERT INTO sessions (token_sha256, created, last_seen,"
                       " issued) VALUES (?, ?, ?, ?)",
                       (sha256_text(token), now, now, now))
        return token

    def session_from_headers(self, headers):
        """The Session of the request's cookie, or None. Slides last_seen
        and says whether the cookie is due to be re-issued."""
        token = token_from_cookie_header(headers.get("Cookie", ""))
        if token is None:
            return None
        key = sha256_text(token)
        row = self._db.one("SELECT last_seen, issued FROM sessions "
                           "WHERE token_sha256 = ?", (key,))
        if row is None:
            return None
        now = self._now()
        idle = (now - db.parse_utc_text(row["last_seen"])).total_seconds()
        if idle > MAX_AGE:
            self.delete_session(token)
            return None
        since_issue = (now - db.parse_utc_text(row["issued"])).total_seconds()
        reissue = since_issue >= REISSUE_AFTER
        if idle >= TOUCH_AFTER or reissue:
            stamp = db.utc_now_text(now)
            with self._db.write() as tx:
                if reissue:
                    tx.execute("UPDATE sessions SET last_seen = ?, issued = ? "
                               "WHERE token_sha256 = ?", (stamp, stamp, key))
                else:
                    tx.execute("UPDATE sessions SET last_seen = ? "
                               "WHERE token_sha256 = ?", (stamp, key))
        return Session(token, reissue)

    def delete_session(self, token):
        with self._db.write() as tx:
            tx.execute("DELETE FROM sessions WHERE token_sha256 = ?",
                       (sha256_text(token),))

    def prune(self):
        """Delete sessions unused for longer than 90 days."""
        cutoff = self._now() - datetime.timedelta(seconds=MAX_AGE)
        with self._db.write() as tx:
            tx.execute("DELETE FROM sessions WHERE last_seen < ?",
                       (db.utc_now_text(cutoff),))

    def session_count(self):
        return self._db.one("SELECT count(*) AS n FROM sessions")["n"]
