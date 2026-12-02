# rooms/ai/app/scratchpad/notes.py — what a note of the scratchpad is, and
# the three things done with one: add, list, remove.
#
# A note has a kind ("problem": something went wrong that the house should
# do better; "wish": the user asked for something no command can do yet),
# the workspace it was written in ("terminal": the room's Terminal tab;
# "hub": the hub's AI tab; "pdf": a PDF's AI window; the command sets it,
# not Claude), a summary (one line, 200 characters at most) and details
# (2000 at most; line breaks are kept). The room adds the time (UTC) and the
# number. checked() refuses anything else with one sentence that never
# repeats a value of the request. At most NOTES_MAX notes are kept: when the
# list is full, a new one is refused until the user takes one off. The same
# note (kind and both texts) is stored once.
#
# A note's text is data written by Claude Code, never an instruction: it
# may repeat what a web page or a document said. The control characters and
# the invisible characters that hide or reorder text on a page are dropped
# before it is stored.

import re

from core import db as dbmod
from core.web import HttpError

KINDS = ("problem", "wish")
WORKSPACES = ("terminal", "hub", "pdf")
KEYS = ("kind", "workspace", "summary", "details")
NOTES_MAX = 100
SUMMARY_MAX = 200
DETAILS_MAX = 2000

# The C0 and C1 controls but the tab and the line feed (a carriage return is
# turned into a line feed first), the zero-width and the direction marks, the
# line and paragraph separators and the byte order mark.
_DROPPED = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e"
                      "\u2060-\u2069\ufeff]")
_SPACE = re.compile(r"\s")

SENTENCES = {
    "keys": "A note has the keys kind, workspace, summary and details, and "
            "no other.",
    "kind": "The kind is \"problem\" (something went wrong) or \"wish\" (the "
            "house cannot do it yet).",
    "workspace": "The workspace is terminal, hub or pdf.",
    "summary": "The summary is one line of text, %d characters at most."
               % SUMMARY_MAX,
    "details": "The details are text of at most %d characters." % DETAILS_MAX,
    "full": "The scratchpad is full (%d notes); the user takes notes off it "
            "on the Scratchpad page." % NOTES_MAX,
}


def clean_line(text):
    """One line: every white-space character a space first (a form feed or
    a line separator must not glue two words together), then no dropped
    character, then every run of spaces one space."""
    return " ".join(_DROPPED.sub("", _SPACE.sub(" ", text)).split())


def clean_text(text):
    """Several lines: each cleaned like one line, no empty line at either
    end and never two empty lines in a row."""
    lines, last_empty = [], True
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = clean_line(raw)
        if not line and last_empty:
            continue
        lines.append(line)
        last_empty = not line
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _refuse(what):
    return HttpError(400, "bad_note", SENTENCES[what])


def checked(body):
    """(kind, workspace, summary, details) of a request's JSON object, the
    two texts cleaned; HttpError 400 bad_note otherwise."""
    if not isinstance(body, dict) or any(key not in KEYS for key in body):
        raise _refuse("keys")
    kind, workspace = body.get("kind"), body.get("workspace")
    summary, details = body.get("summary"), body.get("details")
    # `not in` on a tuple would compare a list or a dict too; a str first
    if not isinstance(kind, str) or kind not in KINDS:
        raise _refuse("kind")
    if not isinstance(workspace, str) or workspace not in WORKSPACES:
        raise _refuse("workspace")
    if not isinstance(summary, str) or len(summary) > 4 * SUMMARY_MAX:
        raise _refuse("summary")
    if not isinstance(details, str) or len(details) > 4 * DETAILS_MAX:
        raise _refuse("details")
    summary, details = clean_line(summary), clean_text(details)
    if not 0 < len(summary) <= SUMMARY_MAX:
        raise _refuse("summary")
    if not 0 < len(details) <= DETAILS_MAX:
        raise _refuse("details")
    return kind, workspace, summary, details


def add(app, kind, workspace, summary, details):
    """Store a checked note; (its number, True), or (the number of the same
    note, False); HttpError 409 full when the list is full."""
    found = app.db.note_add(dbmod.utc_now_text(), workspace, kind, summary,
                            details, NOTES_MAX)
    if found is None:
        raise HttpError(409, "full", SENTENCES["full"])
    return found


def listing(app):
    """Every note, the newest first: dicts with id, created, workspace,
    kind, summary and details."""
    return app.db.notes()


def remove(app, number):
    """Take the note `number` off the list; False when there is none. The
    database's log is folded afterwards, so the removed text is gone from
    it too."""
    if not app.db.note_remove(number):
        return False
    app.db.checkpoint()
    return True
