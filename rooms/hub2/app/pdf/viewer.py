# rooms/hub2/app/pdf/viewer.py — the PDF viewer's page and its files: the
# versioned prefix of the vendored PDF.js tree, the policies of the page
# and of its worker, the check of the page's query, the pin to a named
# version, and the viewer's address for a document (annotate_url).
#
# The vendored tree lives in www/pdfjs/: the upstream release with the
# changes listed in www/pdfjs/MODIFICATIONS.txt (among them web/viewer.html,
# which lists the Pemacs scripts and styles). The viewer
# is opened under /hub/pdfjs/<v>/web/viewer.html with <v> the code hash's
# twelve characters (pages.ASSET_VERSION, "dev" without an app): the
# static hook maps pdfjs/<v>/... onto the tree, so the page's relative
# addresses inherit the prefix and every file under it but the page is
# cached a year (immutable: a new deployment is a new prefix, and a file
# is the same bytes for as long as its prefix is current, so nothing of
# the user's lies in that cache). The page itself is never cached. The
# unprefixed page and a page under an old prefix answer 303 to the current
# prefix with the same query, pinned in the same step; any other file
# under an old prefix is 404. Unprefixed vendored files keep the hub's
# hour.
#
# The page opens only a file of the hub: its query names no file, or one
# `file` that is /hub/documents/<id>/file (optionally ?v=<n>), with at
# most one `back` (the page it was opened from; a value that fails
# backlink.safe_back is dropped by a 303, never refused) and at most one
# `pages=a-b` (the page view). PDF.js reads its parameters with their
# names lowercased and the last one winning, so any other name, a second
# `file` or a `File` is a 400. A `file` without `?v=` is answered with a
# 303 pinned to the document's current version, so the viewer's Save can
# send that version back as its base. When the user chose "download" in
# Settings, an unpinned `file` on a prefixed page (the address
# annotate_url builds for the file browser) is answered with the file
# itself instead; the viewer's own navigation goes through the unprefixed
# page and always lands on a pinned address, so it never meets that rule.

import os
import re
import urllib.parse

from core import backlink, pages, routing, settings, web
from pdf import store

# The meta policy of the vendored viewer.html (PDF.js 6.3.289, legacy
# build), directive for directive; it must match the page's meta tag, so
# a release that changes its policy needs this text changed with it. One directive is the hub's own, added to the
# vendored tag: frame-src 'self' for the AI window, an iframe of the hub's
# terminal page (/hub/ai/frame); without it default-src 'none' would
# refuse the frame in the meta policy whatever the header says.
VIEWER_META_CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
                   "worker-src 'self' blob:; style-src 'self'; "
                   "img-src 'self' blob: data:; media-src blob:; "
                   "font-src 'self' data:; "
                   "connect-src * blob: data:; frame-src 'self'; "
                   "base-uri 'none'; form-action 'none'")


def viewer_header_csp(meta_policy):
    """The header policy of viewer.html: the meta policy (frame-src 'self'
    included) with connect-src tightened to 'self' blob: data:, plus
    frame-ancestors 'none' (the viewer is never framed; a meta policy
    cannot say so). Both policies apply; the stricter wins."""
    directives = []
    for part in meta_policy.split(";"):
        part = part.strip()
        if not part or part.split()[0] in ("connect-src", "frame-ancestors"):
            continue
        directives.append(part)
    directives.append("connect-src 'self' blob: data:")
    directives.append("frame-ancestors 'none'")
    return "; ".join(directives)


VIEWER_CSP = viewer_header_csp(VIEWER_META_CSP)
VIEWER_PAGE = "pdfjs/web/viewer.html"

# The worker parses the untrusted PDF and fetches its fonts, cmaps, wasm
# and colour profile itself; a worker takes the policy of its own answer.
WORKER_CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
              "connect-src 'self' blob: data:")
VIEWER_WORKER = "pdfjs/build/pdf.worker.mjs"

VIEWER = "/hub/pdfjs/web/viewer.html"        # the unprefixed page
VIEWER_FILE = re.compile(r"/hub/documents/[0-9]{1,12}/file(\?v=[0-9]{1,6})?")
_UNPINNED = re.compile(r"/hub/documents/([0-9]{1,12})/file")
VIEWER_PAGES = re.compile(r"([1-9][0-9]{0,5})-([1-9][0-9]{0,5})")
VIEWER_PREFIX = re.compile(r"pdfjs/(?P<v>[0-9a-f]{12}|dev)/(?P<rest>.+)")
NAMES = ("file", "back", "pages")

# The PDF fold of Settings: where a PDF of the file browser opens.
OPEN = settings.Definition(
    "open", "choice", "viewer", "Open PDFs",
    hint="Where a PDF opens from the file browser: in the viewer with "
    "its notes and boxes, or as the plain file (the browser shows or "
    "saves it).", choices=("viewer", "download"),
    choice_labels={"viewer": "In the viewer", "download": "As the file"})


def pdfjs_prefix():
    """The viewer's versioned prefix, /hub/pdfjs/<v>/."""
    return "/hub/pdfjs/%s/" % pages.ASSET_VERSION


def viewer_path():
    """The viewer page under the current prefix."""
    return pdfjs_prefix() + "web/viewer.html"


def annotate_url(doc_id, back="", version=None):
    """The viewer opened on a document: viewer_path()?file=/hub/documents/
    <id>/file (percent-encoded), with `back` (the page it was opened from)
    when given. With `version` the file names it (?v=<n>); without, the
    hub answers the address pinned to the current version, or the file
    itself when the user chose "download"."""
    file = pages.url("documents", int(doc_id), "file",
                     query={"v": int(version)} if version else None)
    query = {"file": file}
    if back:
        query["back"] = back
    return viewer_path() + "?" + urllib.parse.urlencode(
        query, quote_via=urllib.parse.quote)


def viewer_pages(value):
    """(a, b) for a `pages` value of two numbers from 1 with a <= b, else
    None."""
    found = VIEWER_PAGES.fullmatch(value)
    if found is None:
        return None
    first, last = int(found.group(1)), int(found.group(2))
    return (first, last) if first <= last else None


def viewer_query_ok(query):
    """True when the page's query names no file, or exactly one `file`
    that is a hub document's file, with at most one `back` and at most one
    good `pages`, and no other name."""
    if not query:
        return True
    if not set(query) <= set(NAMES) or len(query.get("file", ())) != 1 or \
            any(len(query.get(name, ())) > 1 for name in ("back", "pages")):
        return False
    if "pages" in query and viewer_pages(query["pages"][0]) is None:
        return False
    return VIEWER_FILE.fullmatch(query["file"][0]) is not None


def viewer_clean(query):
    """The accepted query without a `back` that fails backlink.safe_back;
    the rest is kept as it is."""
    if "back" not in query:
        return query
    kept = dict(query)
    if backlink.safe_back(kept["back"][0], None) is None:
        del kept["back"]
    return kept


def _with_query(path, query):
    """`path` with the pairs of `query` (name -> list), or bare."""
    if not query:
        return path
    return path + "?" + urllib.parse.urlencode(
        query, doseq=True, quote_via=urllib.parse.quote)


def unpinned_document(req, clean):
    """The document an unpinned `file` names, when it exists; else None."""
    unpinned = _UNPINNED.fullmatch((clean.get("file") or [""])[0])
    if unpinned is None:
        return None
    return store.documents().get(req.app.db, int(unpinned.group(1)))


def viewer_pinned(req, clean, path=None, doc=None):
    """The address pinned to the current version when `file` names none
    and the document exists, else None. The pairs come in the order file,
    back, pages; a #page= fragment never reaches the server and the
    browser keeps it across the 303. The address is `path` when given
    (the current prefix), else the request's own path."""
    doc = doc or unpinned_document(req, clean)
    if doc is None:
        return None
    pairs = [("file", "/hub/documents/%d/file?v=%d" % (doc["id"],
                                                       doc["version"]))]
    for name in ("back", "pages"):
        if clean.get(name):
            pairs.append((name, clean[name][0]))
    return (path or req.path) + "?" + urllib.parse.urlencode(
        pairs, quote_via=urllib.parse.quote)


def wants_download(req):
    """True when the user chose to open PDFs as the file."""
    return OPEN.value(req.app.db) == "download"


def viewer_page(req, prefix):
    """The page's answer before it is served: a bad query is 400; under
    an old prefix or none, a 303 to the current prefix with the cleaned
    query, pinned in the same step; at the current prefix a dropped `back`
    or an unpinned `file` is a 303 to the same path. None: serve it."""
    if not viewer_query_ok(req.query):
        raise web.HttpError(400)
    clean = viewer_clean(req.query)
    doc = unpinned_document(req, clean)
    if doc is not None and prefix is not None and wants_download(req):
        return web.redirect("/hub/documents/%d/file?v=%d"
                            % (doc["id"], doc["version"]))
    if prefix != "current":
        here = viewer_path()
        return web.redirect(viewer_pinned(req, clean, here, doc) or
                            _with_query(here, clean))
    if clean != req.query:
        return web.redirect(_with_query(req.path, clean))
    pinned = viewer_pinned(req, clean, doc=doc)
    if pinned is not None:
        return web.redirect(pinned)
    return None


def split_prefix(rel):
    """(tree path, prefix) of a static path under pdfjs/: a path under
    the current prefix with "current", under another with "other", an
    unprefixed one with None; (None, None) outside pdfjs/."""
    found = VIEWER_PREFIX.fullmatch(rel)
    if found is not None:
        tree = "pdfjs/" + found.group("rest")
        return tree, ("current" if found.group("v") == pages.ASSET_VERSION
                      else "other")
    if rel.startswith("pdfjs/"):
        return rel, None
    return None, None


def static(req, rel):
    """The feature's static hook: the vendored tree with its policies and
    caching (see the head of this file); None for any other path."""
    tree, prefix = split_prefix(rel)
    if tree is None:
        return None
    if prefix == "other" and tree != VIEWER_PAGE:
        raise web.HttpError(404)
    cache = routing.CACHE_YEAR if prefix == "current" else routing.CACHE_HOUR
    if tree == VIEWER_PAGE:
        if not os.path.isfile(os.path.join(req.app.www_dir, VIEWER_PAGE)):
            raise web.HttpError(404)
        if req.app.auth.session_from_headers(req.headers) is None:
            return web.redirect("/hub/login")
        answer = viewer_page(req, prefix)
        if answer is not None:
            return answer
        return routing.serve_file(req, VIEWER_PAGE, csp=VIEWER_CSP,
                                  cache="no-store")
    if tree == VIEWER_WORKER:
        return routing.serve_file(req, tree, csp=WORKER_CSP, cache=cache)
    # The other vendored files carry no policy of their own (the door's
    # default headers apply), as PDF.js expects of its static files.
    return routing.serve_file(req, tree, csp=None, cache=cache)
