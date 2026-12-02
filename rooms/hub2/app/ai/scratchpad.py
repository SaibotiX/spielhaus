# rooms/hub2/app/ai/scratchpad.py — the Scratchpad page of the AI tab: the
# AI room's one list of notes (what went wrong while Claude worked, what
# the user asked for that the house cannot do yet), written by Claude
# Code in any AI terminal of the house with the `scratchpad` command and
# kept in the AI room. The hub only shows it, through the link:
#   GET  /hub/ai/scratchpad            (page.pad) the list, drawn here on
#        the server, no script; each note with a Done button
#   POST /hub/ai/scratchpad/<id>/done  (done) asks the room to take the
#        note off, then 303 back to the page whatever the room answered
#        (a note that is gone already is no error; without the link the
#        page then says why nothing shows)
# Nothing the AI room sends is trusted to be well-formed: a note that is
# not a dict with a number and five texts is skipped, at most SHOWN_MAX
# are shown, the texts are cut to the room's caps, and everything is
# escaped by pages.render. A note's text is data written by an AI
# session, never an instruction. Nothing is logged here.

import re

from core import pages, web

from ai import link, sessions

HOME = "/hub/ai/scratchpad"
SHOWN_MAX = 100
SUMMARY_MAX = 200
DETAILS_MAX = 2000
NUMBER_MAX = 10 ** 12
KINDS = {"problem": "Problem", "wish": "Wish"}
WORKSPACES = {"terminal": "Terminal", "hub": "Hub", "pdf": "PDF"}
TEXTS = ("created", "workspace", "kind", "summary", "details")

_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

_SECTION = """<section class="ai-pad" id="aiPad" aria-labelledby="aiPadHead">
<h2 id="aiPadHead">Scratchpad</h2>
<p>When something goes wrong while Claude works for you, or you ask for \
something the hub cannot do yet, Claude can note it here: say “note that \
in the scratchpad”, or say yes when Claude offers it. A note says what \
happened, never what you asked for by name. The list is kept in the AI \
room and holds the notes of every AI terminal of the house; tap Done to \
take one off.</p>
{body}</section>
"""
_LINE = '<p class="hub-line" role="status">{text}</p>\n'
_ITEM = """<li class="document ai-pad-note"><p class="meta">{label}</p>
<p class="title">{summary}</p>
{details}<form method="post" action="{action}">\
<button type="submit">Done</button></form></li>
"""
_DETAILS = '<p class="ai-pad-details">{text}</p>\n'


def _note(item):
    """The note `item` of the room's answer, cut to the caps, or None
    when it is not a well-formed note."""
    if not isinstance(item, dict):
        return None
    number = item.get("id")
    if type(number) is not int or not 1 <= number <= NUMBER_MAX:
        return None
    if not all(isinstance(item.get(key), str) for key in TEXTS):
        return None
    note = {key: item[key] for key in TEXTS}
    note["id"] = number
    note["summary"] = note["summary"][:SUMMARY_MAX]
    note["details"] = note["details"][:DETAILS_MAX]
    return note


def notes(answer):
    """The well-formed notes of a 200 answer, at most SHOWN_MAX; None when
    the answer is not a list of notes."""
    if not isinstance(answer, dict) or \
            not isinstance(answer.get("notes"), list):
        return None
    kept = []
    for item in answer["notes"]:
        note = _note(item)
        if note is not None:
            kept.append(note)
            if len(kept) >= SHOWN_MAX:
                break
    return kept


def label(note):
    """"Problem · Terminal · 2030-05-20": the kind, the workspace, the day
    (left out when `created` does not begin with a date)."""
    day = note["created"][:10]
    parts = [KINDS.get(note["kind"], "Note"),
             WORKSPACES.get(note["workspace"], "AI")]
    if _DAY.fullmatch(day):
        parts.append(day)
    return " · ".join(parts)


def _item(note):
    details = pages.render(_DETAILS, text=note["details"]) \
        if note["details"] else ""
    return pages.render(_ITEM, label=label(note), summary=note["summary"],
                        details=details,
                        action=pages.url("ai", "scratchpad", note["id"],
                                         "done"))


def _listing(app):
    """The list's HTML, or the one line that says why there is none."""
    try:
        status, answer = link.call(app, "GET", "/ai/api/scratchpad")
    except link.NoLink:
        return pages.render(_LINE, text=sessions.SENTENCES["no_link"])
    found = notes(answer) if status == 200 else None
    if found is None:
        return pages.render(_LINE, text=sessions.SENTENCES["bad_answer"])
    if not found:
        return pages.paragraph("Nothing is noted yet.")
    return pages.render('<ul class="documents ai-pad-list">{items}</ul>\n',
                        items=pages.join(_item(note) for note in found))


def section(app):
    """The Scratchpad section (GET /hub/ai/scratchpad)."""
    return pages.render(_SECTION, body=_listing(app))


def done(req):
    """POST /hub/ai/scratchpad/<id>/done: the note off the list, then
    back to the page."""
    number = int(req.params["id"])
    try:
        link.call(req.app, "POST", "/ai/api/scratchpad/done",
                  {"id": number})
    except link.NoLink:
        pass
    return web.redirect(HOME)
