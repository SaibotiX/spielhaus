# rooms/hub2/app/files/textedit.py — text files written in the hub: the
# "New text file" form and the editor of a stored text.
#
# A new text is always a .txt file: its line ends become LF, it holds at
# most 100,000 characters (it may be empty), is encoded as UTF-8 and
# checked like an upload (documents.receive: a text that begins like a web
# page is refused, nothing stored), then stored as version 1 of a new file
# in the folder chosen under "Where", its history saying "written in the
# hub". A title already used in that folder gives the form again with what
# was typed and "Keep both". A stored text of a text type opens in the
# editor with its current text (UTF-8, a cp1252 file decoded) and its
# version number as `base`; a Save stores a new version with that base (a
# stale base keeps both versions and offers "Make version N current"; the
# same text as shown adds nothing, so an untouched Save of a CRLF, BOM or
# cp1252 file is "Nothing changed"), always as UTF-8 with the file's own
# ending. The editor's address after a Save carries only numbers
# (`?saved=N`, `&stale=M`, `?same=N`). A text longer than 100,000
# characters is not put into the editor. Everything works without
# a script; nothing typed is logged.

import codecs
import re

from core import pages, routing, web
from files import common, documents, filetypes, folders

render, join, Safe = pages.render, pages.join, pages.Safe

TEXT_MAX = 100000
WRITTEN = "written in the hub"

TITLE_REFUSED = "The title must be 1 to 200 characters."
TEXT_LONG = "A text written here may be at most 100,000 characters."
WEB_PAGE = ("The hub does not store text that begins like a web page; "
            "change the first line and save again.")
ZERO = ("The hub does not store text with a zero character (U+0000); "
        "remove it and save again.")
FORM_REFUSED = "The editor's form was not understood; open the file again."
TOO_LONG = ("This text is too long to edit here. Download it, edit it on "
            "your computer and upload it as a new version.")
STALE = ("Version %d was saved by another device or tab before yours; both "
         "are in the history.")

_NUMBER = re.compile(r"[0-9]{1,6}")

_NEW_FORM = """<form class="text-editor" method="post" \
action="/hub/documents/new-text">
<label>Title <input name="title" maxlength="200" required \
value="{title}"></label>
<label>Where <select name="folder">{options}</select></label>
<label>Text <textarea name="text" rows="20" maxlength="100000">
{text}</textarea></label>
<p class="actions"><button type="submit" class="primary">Save</button>\
{both}</p></form>
"""

_EDIT_FORM = """<form class="text-editor" method="post" action="{action}">
<input type="hidden" name="base" value="{base}">
<label>Text <textarea name="text" rows="20" maxlength="100000">
{text}</textarea></label>
<p class="actions"><button type="submit" class="primary">Save</button>\
<a class="button" href="{doc}">Back to the file</a></p></form>
"""

_BOTH = ('<button type="submit" name="collision" value="both">Keep both'
         '</button>')
_RESTORE = """<form class="text-restore" method="post" action="{action}">\
<button type="submit">Make version {n} current</button></form>
"""


class _Refused(Exception):
    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


def new_url(folder_id=None):
    if folder_id is None:
        return "/hub/documents/new-text"
    return pages.url("documents", "new-text", query={"folder": folder_id})


def editor_url(doc_id):
    return "/hub/documents/%d/text" % doc_id


def _lf(text):
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


# --- a new text ----------------------------------------------------------------

def _new_page(db, typed, error="", collision=False):
    parts = [pages.error_line(error)] if error else []
    parts.append(render(_NEW_FORM, title=typed.get("title", ""),
                        options=common.folder_options(db,
                                                      typed.get("folder", "")),
                        text=typed.get("text", ""),
                        both=Safe(_BOTH) if collision else Safe("")))
    return pages.layout("New text file", join(parts), current="files")


def new_page(req):
    """GET /hub/documents/new-text[?folder=<id>]."""
    folder = req.arg("folder")
    if not _NUMBER.fullmatch(folder) or \
            folders.get(req.app.db, int(folder)) is None:
        folder = ""
    return web.html(_new_page(req.app.db, {"folder": folder}))


def _received(app, text, ext):
    """The typed text as a received file of ending `ext`; _Refused when
    the hub would not store it as that text."""
    if "\x00" in text:
        raise _Refused(ZERO)
    try:
        received = documents.receive(app, [text.encode("utf-8")],
                                     "text." + ext)
    except documents.UploadRefused as refused:
        raise _Refused(WEB_PAGE if refused.sentence == filetypes.REFUSED
                       else refused.sentence) from None
    if received.kind.ext != ext:        # "%PDF-" typed at the start
        documents.discard(received)
        raise _Refused(WEB_PAGE)
    return received


def new_save(req):
    """POST /hub/documents/new-text: title, folder, text, collision=both."""
    app = req.app
    form = req.form()
    typed = {key: common.first(form, key) for key in ("title", "folder",
                                                      "text")}
    typed["text"] = _lf(typed["text"])
    title = documents.clean_title(typed["title"])
    try:
        if title is None:
            raise _Refused(TITLE_REFUSED)
        if len(typed["text"]) > TEXT_MAX:
            raise _Refused(TEXT_LONG)
        try:
            folder = common.parse_id(typed["folder"])
        except ValueError:
            raise _Refused(common.REFUSED["place"]) from None
        received = _received(app, typed["text"], "txt")
        collision = "both" if common.first(form, "collision") == "both" \
            else "ask"
        stored = documents.store(app, received, folder=folder, title=title,
                                 origin="text", collision=collision,
                                 description=WRITTEN)
    except documents.Collision as found:
        return web.html(_new_page(app.db, typed, found.sentence,
                                  collision=True), 409)
    except (_Refused, folders.Invalid) as refused:
        return web.html(_new_page(app.db, typed, refused.sentence), 400)
    return web.redirect(common.document_url(stored.id, {"done": "made"}))


# --- the editor ----------------------------------------------------------------

def _editable_doc(req):
    doc = documents.get(req.app.db, int(req.params["id"]))
    if doc is None or doc["ext"] not in filetypes.TEXT_ENDINGS:
        raise web.HttpError(404)
    return doc


def _stored_text(req, doc):
    """(text after LF, version number) of the current version."""
    found = documents.file_for(req.app, doc["id"])
    if found is None:
        raise web.HttpError(404)
    path, version = found
    with open(path, "rb") as handle:
        data = handle.read(filetypes.TEXT_MAX + 1)
    encoding = "cp1252" if version["ctype"] == filetypes.TEXT_CP1252 \
        else "utf-8-sig"
    return _lf(codecs.decode(data, encoding, "replace")), version["number"]


def _said(req):
    """The sentences of ?saved=, &stale= and ?same= (digits only), with
    the stale base's "Make version M current" form."""
    saved, stale, same = (req.arg(n) for n in ("saved", "stale", "same"))
    parts = []
    if _NUMBER.fullmatch(saved) and _NUMBER.fullmatch(stale):
        action = pages.url("documents", int(req.params["id"]), "versions",
                           int(stale), "restore")
        parts.append(pages.notice(STALE % int(stale)))
        parts.append(render(_RESTORE, action=action, n=int(stale)))
    elif _NUMBER.fullmatch(saved):
        parts.append(pages.notice("Saved as version %d." % int(saved)))
    elif _NUMBER.fullmatch(same):
        parts.append(pages.notice("Nothing changed: this file is version "
                                  "%d already." % int(same)))
    return parts


def _editor_page(doc, text, base, said=(), error=""):
    parts = list(said)
    if error:
        parts.append(pages.error_line(error))
    back = common.document_url(doc["id"])
    if len(text) > TEXT_MAX:
        parts.append(pages.paragraph(TOO_LONG))
        parts.append(render(
            '<p class="actions"><a class="button" href="{h}">Download</a>'
            '<a class="button" href="{d}">Back to the file</a></p>',
            h=common.file_url(doc["id"], download=True), d=back))
    else:
        parts.append(render(_EDIT_FORM, action=editor_url(doc["id"]),
                            base=base, text=text, doc=back))
    return pages.layout(doc["title"], join(parts), current="files",
                        lead=common.type_word(doc["ext"]))


def editor_page(req):
    """GET /hub/documents/<id>/text[?saved=N[&stale=M]|?same=N]."""
    doc = _editable_doc(req)
    text, number = _stored_text(req, doc)
    return web.html(_editor_page(doc, text, number, _said(req)))


def editor_save(req):
    """POST /hub/documents/<id>/text: base, text."""
    app = req.app
    doc = _editable_doc(req)
    form = req.form()
    base, text = common.first(form, "base"), _lf(common.first(form, "text"))
    error = None
    if not _NUMBER.fullmatch(base):
        error = FORM_REFUSED
    elif len(text) > TEXT_MAX:
        error = TEXT_LONG
    if error is None:
        stored, number = _stored_text(req, doc)
        if text == stored:      # an untouched Save of CRLF, BOM or cp1252
            return web.redirect(editor_url(doc["id"]) + "?same=%d" % number)
        try:
            received = _received(app, text, doc["ext"])
            result = documents.add_version(
                app, doc["id"], received, origin="text", base=int(base),
                description=WRITTEN)
        except documents.NotFound:
            raise web.HttpError(404) from None
        except documents.UploadRefused:
            error = WEB_PAGE
        except _Refused as refused:
            error = refused.sentence
    if error is not None:
        shown = text[:TEXT_MAX]
        return web.html(_editor_page(doc, shown, base if _NUMBER.fullmatch(
            base) else doc["version"], error=error), 400)
    address = editor_url(doc["id"])
    if result["unchanged"]:
        return web.redirect(address + "?same=%d" % result["version"])
    if result["stale"]:
        return web.redirect(address + "?saved=%d&stale=%d" % (
            result["version"], result["current_before"]))
    return web.redirect(address + "?saved=%d" % result["version"])


def routes():
    """The text routes; "new-text" never matches an id."""
    text = r"/hub/documents/(?P<id>[0-9]{1,12})/text"
    Route = routing.Route
    return [Route("GET", r"/hub/documents/new-text", new_page, "cookie"),
            Route("POST", r"/hub/documents/new-text", new_save, "cookie"),
            Route("GET", text, editor_page, "cookie"),
            Route("POST", text, editor_save, "cookie")]
