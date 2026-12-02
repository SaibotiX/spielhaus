# rooms/hub2/app/files/common.py — the pieces the files pages and routes
# share: ids from forms, the time, sizes and days in words, the feature's
# settings, where a file opens, the folder choices, the done/refused
# sentences after a redirect, and the password check of the deletes that
# need it only sometimes.
#
# A redirect after a write carries only a key (`done=moved`,
# `refused=exists`), never words of its own, so a link can never put text
# on a page. A PDF opens in the viewer at the address the pdf feature
# builds (pdf.viewer.annotate_url, imported inside the function so this
# package loads without it); until that exists, the plain file address.

import re
import urllib.parse

from core import auth, backlink, pages, timeutil, web
from core import db as dbmod
from files import filetypes, folders

render, join, Safe, url = pages.render, pages.join, pages.Safe, pages.url

_DIGITS = re.compile(r"[0-9]{1,12}")
_FILENAME_BAD = re.compile(r"[\x00-\x1f\x7f/\\]")

SORTS = ("name", "date", "size", "own")
SORT_WORDS = {"name": "Name", "date": "Changed", "size": "Size",
              "own": "Your order"}

DONE = {
    "uploaded": "The file was stored.",
    "folder": "The folder was made.",
    "renamed": "Renamed.",
    "moved": "Moved.",
    "deleted": "Deleted.",
    "saved": "Saved.",
    "restored": "That version is the current one again.",
    "version-deleted": "The version was deleted.",
    "made": "The text file was made.",
    "ordered": "The order was changed.",
}

REFUSED = dict(folders.SENTENCES, **{
    "title": "The title must be 1 to 200 characters.",
    "note": "The note may be at most 1,000 characters.",
    "choose": "Choose at least one file or folder first.",
    "place": "Choose a place from the list.",
    "file": "This kind of file is not stored. Put it into a zip to keep it "
            "anyway.",
    "nofile": "Choose a file first.",
    "large": "The file is larger than the largest upload in Settings.",
    "collision": "There is already a file of that name in this folder; it "
                 "was not stored.",
    "only": "This is the only version; delete the file instead.",
    "gonefile": "That file no longer exists.",
    "form": "The form was not understood.",
})


def now_text(app):
    return dbmod.utc_now_text(app.wall_clock())


def parse_id(text):
    """An id from a query or form field; None when empty; ValueError when
    it is not a plain number."""
    text = (text or "").strip()
    if not text:
        return None
    if not _DIGITS.fullmatch(text):
        raise ValueError("id")
    return int(text)


def first(form, name):
    return (form.get(name) or [""])[0]


def json_refusal(status, sentence, **extra):
    return web.as_json(dict({"error": web.error_class(status),
                             "sentence": sentence}, **extra), status)


def check_password(req, form):
    """The hub password of a form whose delete needs it only sometimes
    (a folder with contents, the bulk delete): 403 "password" when wrong,
    after the same pause as a failed login."""
    if not req.app.auth.check_form_password(form):
        auth.failure_pause(req.app.login_delay)
        raise web.HttpError(403, "password")


# --- settings ------------------------------------------------------------------

def setting(app, key):
    return app.settings.value("files", key)


def sort_of(req):
    """The sort of a list: `?sort=` when it is one of SORTS, else the
    default from Settings."""
    chosen = req.arg("sort")
    return chosen if chosen in SORTS else setting(req.app, "sort")


def upload_limit(app):
    """The largest upload in bytes (Settings, in MB of 1,000,000 bytes,
    never above the hub's cap)."""
    return min(app.settings.int_value("files", "upload_mb") * 1000000,
               web.CAP_DOCUMENT)


def collision_default(app):
    return setting(app, "collision")


# --- words ---------------------------------------------------------------------

def size_text(size):
    if size >= 1000 * 1000:
        return "%.1f MB" % (size / 1000000)
    if size >= 1000:
        return "%d KB" % (size // 1000)
    return "%d bytes" % size


def day_text(utc_text, tz, with_time=False):
    """"Mon 20 May" (with the year when it is not this year, and the local
    time when asked) for a stored UTC time."""
    local = timeutil.utc_to_local(dbmod.parse_utc_text(utc_text), tz)
    text = pages.day_label(local.date())
    if local.year != timeutil.today(tz).year:
        text += " %d" % local.year
    if with_time:
        text += ", %02d:%02d" % (local.hour, local.minute)
    return text


def download_name(title, ext):
    """`filename*` for a download: the title without control characters
    and path separators, then the ending, percent-encoded UTF-8."""
    clean = " ".join(_FILENAME_BAD.sub(" ", title).split()) or "file"
    return "UTF-8''" + urllib.parse.quote(clean + "." + ext, safe="")


def type_word(ext):
    return filetypes.label(ext)


# --- addresses -----------------------------------------------------------------

def folder_url(folder_id, query=None):
    """The browser at a folder (None: the root)."""
    if folder_id is None:
        return url("files", query=query)
    return url("files", "folder", folder_id, query=query)


def back_to(folder_id, **query):
    """A redirect to the browser at a folder with a key or two."""
    return web.redirect(folder_url(folder_id, query=query or None))


def here(default="/hub/files"):
    """The address of the page being drawn (checked), for a form's
    `back`."""
    return backlink.safe_back(pages.request_path() or "", default)


def return_to(form, default, drop=(), **keys):
    """A redirect to the form's checked `back` (else `default`) with its
    old done/refused keys (and the keys in `drop`) replaced by `keys`."""
    back = backlink.safe_back(first(form, "back"), default)
    path, _sep, query = back.partition("?")
    gone = ("done", "refused") + tuple(drop)
    pairs = [(k, v) for k, v in urllib.parse.parse_qsl(
        query, keep_blank_values=True) if k not in gone]
    pairs += sorted(keys.items())
    if pairs:
        path += "?" + urllib.parse.urlencode(pairs,
                                             quote_via=urllib.parse.quote)
    return web.redirect(path)


def document_url(doc_id, query=None):
    return url("documents", doc_id, query=query)


def file_url(doc_id, version=None, download=False):
    query = {}
    if version:
        query["v"] = int(version)
    if download:
        query["download"] = 1
    return url("documents", doc_id, "file", query=query or None)


def viewer_url(doc_id, back):
    """The PDF viewer's address from the pdf feature, or the plain file
    address while that feature has none."""
    try:
        from pdf import viewer
        build = viewer.annotate_url
    except (ImportError, AttributeError):
        return file_url(doc_id)
    return build(doc_id, back)


def open_href(doc, back=""):
    """Where a file opens: a PDF in the viewer, a text in the editor, every
    other kind at its file address (inline or a download)."""
    if doc["ext"] == "pdf":
        return viewer_url(doc["id"], back)
    if doc["ext"] in filetypes.TEXT_ENDINGS:
        return url("documents", doc["id"], "text")
    return file_url(doc["id"])


def opens_inline(doc):
    return doc["ext"] in filetypes.TEXT_ENDINGS or \
        filetypes.is_inline(doc["ext"], doc["ctype"])


# --- choices -------------------------------------------------------------------

def option(value, label, chosen):
    selected = Safe(" selected") if str(value) == str(chosen) else Safe("")
    return render('<option value="{v}"{s}>{l}</option>', v=value, s=selected,
                  l=label)


def folder_options(db, chosen="", leave_out=None, root_label="Files (top)"):
    """The root and every folder by its path; `leave_out` (a folder id)
    drops that folder and everything inside it (a folder's move)."""
    skip = set(folders.subtree_ids(db, leave_out)) if leave_out else set()
    parts = [option("", root_label, chosen)]
    parts += [option(fid, text, chosen) for fid, text in folders.all_paths(db)
              if fid not in skip]
    return join(parts)


def messages(req):
    """The notice and the refusal of a page's `done` and `refused` keys."""
    parts = []
    done = DONE.get(req.arg("done"))
    if done:
        parts.append(pages.notice(done))
    refused = REFUSED.get(req.arg("refused"))
    if refused:
        parts.append(pages.error_line(refused))
    return join(parts)


def refusal_key(sentence):
    """The REFUSED key of a sentence ("form" for an unknown one)."""
    for key, words in REFUSED.items():
        if words == sentence:
            return key
    return "form"
