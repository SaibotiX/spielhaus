# rooms/ai/app/scratchpad/routes.py — the Scratchpad tab and the
# scratchpad's API (what a note is: scratchpad/notes.py).
#
# GET /ai/scratchpad draws the list, newest first: per note its kind,
# workspace and day, the summary, the details with their line breaks and a
# Done button; "Done" posts to /ai/scratchpad/<id>/done, which takes the
# note off and answers 303 to the page with ?said=done (or said=gone when
# there was no such note). The page is drawn on the server, holds no
# script, and every value of a note goes through pages.render (escaped); a
# kind or workspace the room does not know shows as "Note" or "AI".
#
# The API: GET /ai/api/scratchpad (key or cookie) lists the notes; POST
# /ai/api/scratchpad (the link's socket only: 404 on TCP, even with the
# key; at most 64 KB) adds one, 201 when it is new, 200 with the number of
# the same note when it is there already; POST /ai/api/scratchpad/done (key
# or cookie) {"id": <number>} takes one off. A refusal is one sentence that
# never repeats a value of the request.

from core import pages
from core.pages import join, render
from core.web import HttpError, Route, json_response, page_response, redirect
from scratchpad import notes

CAP_NOTE = 64 * 1024
ID_MAX = 10 ** 12
SAID = {"done": "That note is off the list.",
        "gone": "That note was off the list already."}
KIND_WORDS = {"problem": "Problem", "wish": "Wish"}
WORKSPACE_WORDS = {"terminal": "Terminal", "hub": "Hub", "pdf": "PDF"}
BAD_ID = "Give the note's number as \"id\"."
UNKNOWN = "There is no such note."


def words(table, value, fallback):
    """The word for a known value; `fallback` for anything else (a list,
    a number or an unknown word from a hand-edited database)."""
    return table.get(value, fallback) if isinstance(value, str) else fallback


# -- the page --------------------------------------------------------------------------

_INTRO = """<section class="ai-card">
<p>When something goes wrong while Claude works for you, or you ask for something the
house cannot do yet, Claude can note it here: say “note that in the scratchpad”, or say
yes when Claude offers it. A note says what happened, never what you asked for by name.
The operator reads them to mend what went wrong;
tap Done to take one off the list.</p>
</section>
"""

_NOTE = """<li class="ai-card ai-pad">
<p class="ai-note ai-pad-meta">{kind} · {workspace} · {day}</p>
<h3 class="ai-pad-summary">{summary}</h3>
<p class="ai-pad-text">{details}</p>
<form class="ai-small" method="post" action="{action}">
<button type="submit" class="ai-button">Done</button>
</form>
</li>
"""


def note_card(note):
    number = note.get("id")
    action = "/ai/scratchpad/%d/done" % number if type(number) is int else "/ai/scratchpad"
    return render(_NOTE,
                  kind=words(KIND_WORDS, note.get("kind"), "Note"),
                  workspace=words(WORKSPACE_WORDS, note.get("workspace"), "AI"),
                  day=str(note.get("created") or "")[:10],
                  summary=str(note.get("summary") or ""),
                  details=str(note.get("details") or ""), action=action)


def page_html(listing, said=""):
    parts = [render(_INTRO), render('<h2 class="ai-heading">Notes</h2>\n')]
    if not listing:
        parts.append(render('<p class="ai-note">Nothing is noted yet.</p>\n'))
    else:
        if len(listing) >= notes.NOTES_MAX:
            parts.append(render(
                '<p class="ai-note">The list is full ({n} notes): Claude cannot '
                'note anything more until you take a note off.</p>\n',
                n=notes.NOTES_MAX))
        parts.append(render('<ul class="ai-pad-list">\n{items}</ul>\n',
                            items=join(note_card(note) for note in listing)))
    return pages.layout("Scratchpad · The AI room", join(parts),
                        current="scratchpad", said=said)


def page(app, req):
    return page_response(page_html(notes.listing(app), SAID.get(req.arg("said"), "")))


def done_post(app, req):
    gone = not notes.remove(app, int(req.params["id"]))
    return redirect(pages.url("/ai/scratchpad", said="gone" if gone else "done"))


# -- the API ---------------------------------------------------------------------------

def api_list(app, req):
    return json_response({"notes": notes.listing(app), "max": notes.NOTES_MAX})


def api_add(app, req):
    kind, workspace, summary, details = notes.checked(req.json("bad_note"))
    number, new = notes.add(app, kind, workspace, summary, details)
    return json_response({"ok": True, "id": number, "new": new}, 201 if new else 200)


def api_done(app, req):
    number = req.json("bad_id").get("id")
    # type() and not isinstance(): True is an int to isinstance
    if type(number) is not int or not 1 <= number <= ID_MAX:
        raise HttpError(400, "bad_id", BAD_ID)
    if not notes.remove(app, number):
        raise HttpError(404, "unknown_note", UNKNOWN)
    return json_response({"ok": True})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("GET", r"/ai/scratchpad", bind(page), "cookie", "page"),
        Route("POST", r"/ai/scratchpad/(?P<id>[0-9]{1,12})/done", bind(done_post),
              "cookie", "page"),
        Route("GET", r"/ai/api/scratchpad", bind(api_list), "key-or-cookie", "json"),
        Route("POST", r"/ai/api/scratchpad", bind(api_add), "key", "json", CAP_NOTE,
              socket_only=True),
        Route("POST", r"/ai/api/scratchpad/done", bind(api_done), "key-or-cookie",
              "json"),
    ]
