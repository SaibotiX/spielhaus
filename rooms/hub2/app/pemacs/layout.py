# rooms/hub2/app/pemacs/layout.py — the windows' places in Pemacs, kept in
# the Settings value pemacs.viewer_layout, and the split screen of one
# document, kept in the table viewer_layouts.
#
# The windows' value is "" (every window at the default of
# www/pemacs/pemacs-frame-places.js) or
#   {"v": 1, "panels": {"<name>": <place>, ...}}
# with a place {"place": "dock", "edge": "left"|"right"|"bottom",
# "size": 10..60}, {"place": "float", "x", "y", "w", "h"} in whole
# percent (w and h 15 to 90, x + w and y + h at most 100) or
# {"place": "anchored", "x", "y"} (an anchored window the user dragged,
# whole percent 0 to 95, no w or h: its width is its own and its height
# follows its content); names of 1 to 20 lower-case letters, at most 16
# windows (MAX_PANELS), one docked window per edge, no other member, at
# most 4,000 characters as sent and in the canonical form
# (hubFramePlaces.clean is this checker's twin in the browser). A place of
# the kind "layer" and the names the frame never keeps (NEVER_STORED: the
# File menu "pages" and the bar's windows "barmore" and "gear") are
# refused, as the twin refuses them. post() (POST /hub/settings/viewer, a
# form field `layout`, "" resets and leaves no stored row) refuses what
# check_stored refuses before the save. GET /hub/shortcuts.json answers panels_value()
# as `layout` (shortcutpage.py). A phone's sheet is never stored here.
#
# The split screen of one document: the row of viewer_layouts
# (document, layout, updated), its value
#   {"v": 1, "split": "cols"|"rows"|"four", "sizes": [10..90] (two for
#    "four"), "panes": [{"kind": "app"}, <pdf|empty>, ...]}
# with two panes for cols and rows and four for four, the first and only
# `app` first; a pdf pane {"kind": "pdf", "document": 1-12 digits, "page":
# 1-6 digits, "zoom": "width"|"page"|25..400} (never its version: a pane
# opens the current one), an empty one {"kind": "empty"}; nothing else. It
# is checked by check_split (the same canonical form) and kept or deleted
# by GET /hub/documents/<id>/layout.json and POST /hub/documents/<id>/
# layout (cookie, JSON answers); the row goes with its document by the
# cascade and is exported. Nothing here logs: a refusal names nothing.

import json
import re
import sqlite3

from core import db as dbmod
from core import web
from pemacs import prefs, store

NAME = re.compile(r"[a-z]{1,20}")
NEVER_STORED = frozenset({"pages", "barmore", "gear"})
MAX_PANELS = 16                      # names, of every kind
MAX_TEXT = 4000
EDGES = ("left", "right", "bottom")
SIZE_MIN, SIZE_MAX = 10, 60          # a docked window, whole percent
SPAN_MIN, SPAN_MAX = 15, 90          # a floating window's w and h
ANCHOR_MAX = 95                      # an anchored window's x and y
REFUSED = "The panel layout could not be read; nothing was saved."


def _whole(value, low, high):
    """A whole number from low to high (a JSON true or 20.0 is none)."""
    return type(value) is int and low <= value <= high


def _dock(place):
    if set(place) != {"place", "edge", "size"}:
        return False
    return place["edge"] in EDGES and _whole(place["size"], SIZE_MIN,
                                             SIZE_MAX)


def _float(place):
    if set(place) != {"place", "x", "y", "w", "h"}:
        return False
    if not (_whole(place["w"], SPAN_MIN, SPAN_MAX) and
            _whole(place["h"], SPAN_MIN, SPAN_MAX)):
        return False
    return (_whole(place["x"], 0, 100 - place["w"]) and
            _whole(place["y"], 0, 100 - place["h"]))


def _anchored(place):
    """An anchored window's place: x and y only, whole 0 to ANCHOR_MAX."""
    if set(place) != {"place", "x", "y"}:
        return False
    return (_whole(place["x"], 0, ANCHOR_MAX) and
            _whole(place["y"], 0, ANCHOR_MAX))


def _panel(name, place):
    """True for a window's name and a place of the shape above (dock,
    float or anchored)."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        return False
    if name in NEVER_STORED:
        return False
    if not isinstance(place, dict):
        return False
    kind = place.get("place")        # "layer" and the rest fall through
    if kind == "dock":
        return _dock(place)
    if kind == "float":
        return _float(place)
    if kind == "anchored":
        return _anchored(place)
    return False


def canonical(value):
    """The one canonical text of a JSON value (sorted, compact)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def check_stored(text):
    """The canonical text of a layout that passes, "" for "", else None."""
    if not isinstance(text, str):
        return None
    if text == "":
        return ""
    if len(text) > MAX_TEXT:            # as typed, and canonical below
        return None
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or set(value) != {"v", "panels"}:
        return None
    if type(value["v"]) is not int or value["v"] != 1:
        return None
    panels = value["panels"]
    if not isinstance(panels, dict) or len(panels) > MAX_PANELS:
        return None
    edges = []
    for name, place in panels.items():
        if not _panel(name, place):
            return None
        if place["place"] == "dock":
            edges.append(place["edge"])
    if len(edges) != len(set(edges)):
        return None
    out = canonical(value)
    return out if len(out) <= MAX_TEXT else None


def panels_value(db):
    """The stored layout as an object, or None ("" or a value that no
    longer passes)."""
    stored = check_stored(prefs.VIEWER_LAYOUT.value(db))
    return json.loads(stored) if stored else None


def post(req):
    """POST /hub/settings/viewer: `layout` (the JSON text; "" resets).
    The shape is checked before the save; a refusal stores nothing."""
    form = req.form()
    if "layout" not in form:
        return web.as_json({"ok": False, "sentence": REFUSED}, 400)
    text = check_stored(form["layout"][0].strip())
    if text is None:
        return web.as_json({"ok": False, "sentence": REFUSED}, 400)
    if not prefs.save(req.app.db, prefs.VIEWER_LAYOUT, text):
        return web.as_json({"ok": False, "sentence": REFUSED}, 400)
    return web.as_json({"ok": True})


# --- the split screen of one document ------------------------------------

# The cap guards the stored text; a valid value's canonical text stays under
# 400 characters (four panes, 12-digit ids, 6-digit pages), so a valid
# value never reaches it.
SPLIT_MAX = 4000
SPLITS = ("cols", "rows", "four")
ZOOMS = ("width", "page")
SPLIT_SIZE_MIN, SPLIT_SIZE_MAX = 10, 90     # a line's place, whole percent
ZOOM_MIN, ZOOM_MAX = 25, 400
DOCUMENT_MAX = 10 ** 12 - 1                 # 1 to 12 digits
PAGE_MAX = 10 ** 6 - 1                      # 1 to 6 digits
SPLIT_REFUSED = ("The split screen's layout could not be read; nothing was "
                 "saved.")
_COUNTS = {"cols": (1, 2), "rows": (1, 2), "four": (2, 4)}


def _pdf_pane(pane):
    if set(pane) != {"kind", "document", "page", "zoom"}:
        return False
    zoom = pane["zoom"]
    zoom_ok = (zoom in ZOOMS if isinstance(zoom, str)
               else _whole(zoom, ZOOM_MIN, ZOOM_MAX))
    return (zoom_ok and _whole(pane["document"], 1, DOCUMENT_MAX) and
            _whole(pane["page"], 1, PAGE_MAX))


def _pane(pane):
    """True for a pane other than the first of the shape above."""
    if not isinstance(pane, dict):
        return False
    kind = pane.get("kind")
    if kind == "pdf":
        return _pdf_pane(pane)
    if kind == "empty":
        return set(pane) == {"kind"}
    return False


def check_split(text):
    """The canonical text of a split-screen layout that passes, else None."""
    if not isinstance(text, str):
        return None
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or set(value) != {"v", "split", "sizes",
                                                     "panes"}:
        return None
    if type(value["v"]) is not int or value["v"] != 1:
        return None
    split, sizes, panes = value["split"], value["sizes"], value["panes"]
    if not isinstance(split, str) or split not in SPLITS:
        return None
    count_sizes, count_panes = _COUNTS[split]
    if not isinstance(sizes, list) or len(sizes) != count_sizes:
        return None
    if not all(_whole(size, SPLIT_SIZE_MIN, SPLIT_SIZE_MAX)
               for size in sizes):
        return None
    if not isinstance(panes, list) or len(panes) != count_panes:
        return None
    if panes[0] != {"kind": "app"}:            # the primary pane, once
        return None
    if not all(_pane(pane) for pane in panes[1:]):
        return None
    out = canonical(value)
    return out if len(out) <= SPLIT_MAX else None


def get_split(db, document_id):
    """The stored split screen of a document as an object, or None (no row,
    or a value that no longer passes)."""
    row = db.one("SELECT layout FROM viewer_layouts WHERE document = ?",
                 (document_id,))
    if row is None:
        return None
    stored = check_split(row["layout"])
    return None if stored is None else json.loads(stored)


def delete_split(db, document_id):
    """The split screen closed: the row goes."""
    with db.write() as tx:
        tx.execute("DELETE FROM viewer_layouts WHERE document = ?",
                   (document_id,))


class NotFound(Exception):
    """The document went in the meantime (the foreign key refused)."""


def save_split(db, document_id, text, now_text):
    """Stores the canonical text (one row per document); "" deletes it. A
    refused value raises ValueError, a document deleted in between
    NotFound; neither stores anything. The route checks the document."""
    if text == "":
        delete_split(db, document_id)
        return
    stored = check_split(text)
    if stored is None:
        raise ValueError("layout")
    try:
        with db.write() as tx:
            tx.execute("INSERT INTO viewer_layouts (document, layout, "
                       "updated) "
                       "VALUES (?, ?, ?) ON CONFLICT (document) DO UPDATE "
                       "SET layout = excluded.layout, updated = "
                       "excluded.updated", (document_id, stored, now_text))
    except sqlite3.IntegrityError:
        raise NotFound() from None


def _document_id(req):
    document_id = int(req.params["id"])
    if store.documents().get(req.app.db, document_id) is None:
        raise web.HttpError(404)
    return document_id


def layout_json(req):
    """GET /hub/documents/<id>/layout.json: the stored split or null."""
    document_id = _document_id(req)
    return web.as_json({"ok": True,
                        "layout": get_split(req.app.db, document_id)})


def layout_post(req):
    """POST /hub/documents/<id>/layout: `layout` (the JSON; "" deletes)."""
    document_id = _document_id(req)
    form = req.form()
    if "layout" not in form:
        return web.as_json({"ok": False, "sentence": SPLIT_REFUSED}, 400)
    try:
        save_split(req.app.db, document_id, form["layout"][0].strip(),
                   dbmod.utc_now_text())
    except ValueError:
        return web.as_json({"ok": False, "sentence": SPLIT_REFUSED}, 400)
    except NotFound:
        raise web.HttpError(404) from None
    return web.as_json({"ok": True})
