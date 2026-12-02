# rooms/hub2/app/ai/sessions.py — the AI terminal sessions the hub starts
# in the AI room, and their bearer tokens.
#
# A session is named "hub" (the general one on /hub/ai, every op) or
# "pdf-<document id>" (the PDF viewer's window, limited to that PDF).
# start() mints a token (secrets.token_urlsafe(32)), writes the session's
# guide (guide.py) and asks the AI room over the link to start Claude Code
# with both; only when the room answers "created" is the token's SHA-256
# stored in ai_sessions (a live session keeps its first token: the room
# ignores a second one). A live session the hub holds no row for (its row
# was lost) is ended and started again, since its token is unknown here.
# verify() is the link's login: the bearer header's token, hashed, looked
# up. status() lists the sessions the hub started that are still alive in
# the AI room and prunes the rows of the others, but only when the room
# answered; without the link it answers link false and empty lists.
# A token is never logged, never put in a URL, an argv or an answer.

import hashlib
import re
import secrets

from core import db as dbmod
from files import documents

from ai import guide, link

NAME_RE = re.compile(r"hub|pdf-[1-9][0-9]{0,11}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
MAX_SESSIONS = 4
DOC_MAX = 10 ** 12 - 1

SENTENCES = {
    "no_link": "The AI room cannot be reached; check that it is running.",
    "no_claude": "Claude Code is not installed in the AI room yet; fetch it "
                 "in the AI room's Settings first.",
    "too_many": "Four AI sessions are open already; end one first.",
    "unknown_doc": "That file no longer exists.",
    "not_pdf": "Only a PDF can have its own AI session.",
    "bad_name": "There is no such session.",
    "bad_kind": "Start a session of kind hub, or kind pdf with a doc.",
    "bad_answer": "The AI room did not accept the request.",
}


class Refusal(Exception):
    """A refused request: HTTP status, error code and its sentence."""

    def __init__(self, status, error):
        super().__init__(error)
        self.status = status
        self.error = error
        self.sentence = SENTENCES[error]


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def verify(app, header):
    """The session row {name, kind, document} whose token the header
    `Bearer <token>` carries, or None."""
    if not isinstance(header, str) or not header.startswith("Bearer "):
        return None
    token = header[len("Bearer "):].strip()
    if not TOKEN_RE.fullmatch(token):
        return None
    row = app.db.one("SELECT name, kind, document FROM ai_sessions WHERE "
                     "token = ?", (digest(token),))
    return None if row is None else dict(row)


def pdf_document(app, doc_id):
    """The document row of a PDF a session may work on; Refusal."""
    if type(doc_id) is not int or not 1 <= doc_id <= DOC_MAX:
        raise Refusal(404, "unknown_doc")
    row = documents.get(app.db, doc_id)
    if row is None:
        raise Refusal(404, "unknown_doc")
    if row["ext"] != "pdf":
        raise Refusal(400, "not_pdf")
    return row


def _store(app, name, kind, document, token):
    now = dbmod.utc_now_text(app.wall_clock())
    with app.db.write() as tx:
        tx.execute("DELETE FROM ai_sessions WHERE name = ?", (name,))
        tx.execute("INSERT INTO ai_sessions (name, token, kind, document, "
                   "created) VALUES (?, ?, ?, ?, ?)",
                   (name, digest(token), kind, document, now))


def _known(app, name):
    return app.db.one("SELECT 1 FROM ai_sessions WHERE name = ?",
                      (name,)) is not None


def _ask(app, payload):
    """POST the session to the AI room; True created, False live already;
    Refusal for anything else."""
    try:
        status, answer = link.call(app, "POST", "/ai/api/link/sessions",
                                   payload)
    except link.NoLink:
        raise Refusal(503, "no_link") from None
    error = answer.get("error") if isinstance(answer, dict) else None
    if status == 201:
        return True
    if status == 200:
        return False
    if status == 409 and error == "too_many":
        raise Refusal(409, "too_many")
    if status == 503 and error == "no_claude":
        raise Refusal(503, "no_claude")
    raise Refusal(502, "bad_answer")


def start(app, kind, doc_id=None):
    """Start (or find) the session of `kind`; {"name", "created"}."""
    if kind == "hub" and doc_id is None:
        name, row = "hub", None
    elif kind == "pdf":
        row = pdf_document(app, doc_id)
        name = "pdf-%d" % row["id"]
    else:
        raise Refusal(400, "bad_kind")
    for _attempt in range(2):
        token = secrets.token_urlsafe(32)
        payload = {"name": name, "kind": kind, "token": token,
                   "guide": guide.build(app, kind, name, row)}
        if _ask(app, payload):
            _store(app, name, kind, row["id"] if row else None, token)
            return {"name": name, "created": True}
        if _known(app, name):
            return {"name": name, "created": False}
        end(app, name)          # alive without a row: its token is lost
    raise Refusal(502, "bad_answer")


def end(app, name):
    """End a session in the AI room and forget its row."""
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise Refusal(400, "bad_name")
    try:
        status, _answer = link.call(app, "POST", "/ai/api/terminal/end",
                                    {"name": name})
    except link.NoLink:
        raise Refusal(503, "no_link") from None
    if status not in (200, 404):
        raise Refusal(502, "bad_answer")
    with app.db.write() as tx:
        tx.execute("DELETE FROM ai_sessions WHERE name = ?", (name,))


def _offline():
    return {"link": False, "claude": {"installed": False, "logged_in": None},
            "sessions": [], "max": MAX_SESSIONS}


def _flag(value):
    return value if value in (True, False, None) else None


def status(app):
    """GET /hub/api/ai/status: the AI room's terminals and its own status
    (GET /ai/api/status), the hub's sessions among them; prunes gone
    sessions."""
    rows = app.db.dicts("SELECT name, token, kind, document, created FROM "
                        "ai_sessions ORDER BY created, name")
    try:
        code, terminals = link.call(app, "GET", "/ai/api/terminal")
        room_code, room = link.call(app, "GET", "/ai/api/status")
    except link.NoLink:
        return _offline()
    if code != 200 or not isinstance(terminals, dict) or \
            not isinstance(terminals.get("sessions"), list):
        return _offline()
    live = {item["name"]: item for item in terminals["sessions"]
            if isinstance(item, dict) and isinstance(item.get("name"), str)}
    kept, gone = [], []
    for row in rows:
        info = live.get(row["name"])
        if info is None or info.get("alive") is not True:
            gone.append(row)
            continue
        entry = {"name": row["name"], "kind": row["kind"], "alive": True,
                 "attached": info.get("attached") is True,
                 "started": str(info.get("started") or row["created"])}
        if row["document"] is not None:
            entry["doc"] = row["document"]
        kept.append(entry)
    if gone:
        with app.db.write() as tx:
            for row in gone:
                tx.execute("DELETE FROM ai_sessions WHERE name = ? AND "
                           "token = ?", (row["name"], row["token"]))
    room = room if room_code == 200 and isinstance(room, dict) else {}
    claude = room.get("claude") if isinstance(room.get("claude"), dict) \
        else {}
    top = terminals.get("max")
    return {"link": True,
            "claude": {"installed": claude.get("verified") is True,
                       "logged_in": _flag(room.get("login"))},
            "sessions": kept,
            "max": top if type(top) is int else MAX_SESSIONS}
