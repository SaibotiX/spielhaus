# rooms/hub2/app/pemacs/state.py — one file's Pemacs state: its check and
# its storage in the table pemacs_files (document, data, rev, updated; the
# row goes with its document by the cascade).
# State: {"v": 1, "next": int, "boxes": [box...], "file": {"beside": bool}};
#   a box {"id", "page", "shape", "geometry", "number", "kind", "question",
#   "answer", "hint", "chart"}. At most MAX_BOXES boxes, MAX_CHARS
#   characters as sent, ids unique; geometry fractions 0..1 at 4 decimals
#   (rect/ellipse l,t,w,h with w,h >= MIN_SIDE inside the page; polygon
#   3..100 points); a chart as chart.clean accepts it. Unknown keys are
#   refused; a missing optional key takes its default.
# A file without a row reads as the empty state at revision 0; the first
# save on revision 0 makes the row at revision 1. The routes check that
# the document exists (files.documents.get); the foreign key refuses a row
# for a document deleted in between (NotFound). A save names the
# revision it was made on; another one is a Conflict carrying the stored
# revision and state, and nothing is stored.
# API: check_state(obj) -> canonical dict | ValueError(sentence);
#   get_state(db, id) -> (rev, state); get_rev(db, id) -> rev; save_state(db, id, rev, state, now)
#   -> new rev | Conflict | ValueError | NotFound. A refusal sentence
#   never repeats what was sent; nothing is logged.

import json
import math
import sqlite3

from pemacs import chart

MAX_BOXES = 5000
MAX_CHARS = 2000000
ID_MAX = 10 ** 12 - 1
PAGE_MAX = 10 ** 6 - 1
NUMBER_MAX = 10 ** 6
TEXT_MAX = {"question": 500, "answer": 2000, "hint": 500}
SHAPES = ("rect", "ellipse", "polygon")
KINDS = ("box", "text")
MIN_SIDE = 0.005
TOLERANCE = 0.0001
EPSILON = 1e-9
POINTS_MIN, POINTS_MAX = 3, 100
BOX_KEYS = frozenset(("id", "page", "shape", "geometry", "number", "kind",
                      "question", "answer", "hint", "chart"))
BOX_NEEDED = frozenset(("id", "page", "shape", "geometry", "number"))
STATE_KEYS = frozenset(("v", "next", "boxes", "file"))
FILE_DEFAULTS = {"beside": False}
CHART_KEYS = frozenset(("version", "kind", "frame", "categories", "series",
                        "unit", "unit_text", "orientation", "signed",
                        "inner", "base", "ask"))

REFUSED = "Not saved: the boxes could not be read."
TOO_MANY = "Not saved: at most 5,000 boxes."
TOO_LARGE = "Not saved: the boxes are too large."
GEOMETRY = "Not saved: a box lies off the page or is too small."
TWICE = "Not saved: two boxes share an id."
TOO_LONG = "Not saved: a question, answer or hint is too long."
CHART = "Not saved: "

_ROW = "SELECT data, rev FROM pemacs_files WHERE document = ?"
_INSERT = ("INSERT INTO pemacs_files (document, data, rev, updated) VALUES "
           "(?, ?, 1, ?)")
_UPDATE = ("UPDATE pemacs_files SET data = ?, rev = ?, updated = ? WHERE "
           "document = ?")


class NotFound(Exception):
    """No document with that id."""


class Conflict(Exception):
    """A save on a stale revision: the stored revision and state."""

    def __init__(self, rev, state):
        super().__init__("conflict")
        self.rev = rev
        self.state = state


def dumps(value):
    """The one canonical text of a JSON value (sorted, compact)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def empty():
    """The state of a file nothing was saved for."""
    return {"v": 1, "next": 1, "boxes": [], "file": dict(FILE_DEFAULTS)}


def _whole(value, low, high):
    """A whole number from low to high (a JSON true or 2.0 is none)."""
    return type(value) is int and low <= value <= high


def _fraction(value):
    """A finite number 0..1 rounded to 4 decimals, else GEOMETRY."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(GEOMETRY)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError(GEOMETRY)
    return round(float(value), 4)


def _rect(geometry):
    if not isinstance(geometry, dict) or set(geometry) != {"l", "t", "w",
                                                           "h"}:
        raise ValueError(GEOMETRY)
    l, t, w, h = (_fraction(geometry[k]) for k in ("l", "t", "w", "h"))
    if l + w > 1 + TOLERANCE + EPSILON or t + h > 1 + TOLERANCE + EPSILON:
        raise ValueError(GEOMETRY)
    w, h = min(w, round(1 - l, 4)), min(h, round(1 - t, 4))
    if w + EPSILON < MIN_SIDE or h + EPSILON < MIN_SIDE:
        raise ValueError(GEOMETRY)
    return {"l": l, "t": t, "w": w, "h": h}


def _polygon(geometry):
    if not isinstance(geometry, dict) or set(geometry) != {"points"}:
        raise ValueError(GEOMETRY)
    points = geometry["points"]
    if not isinstance(points, list) or \
            not POINTS_MIN <= len(points) <= POINTS_MAX:
        raise ValueError(GEOMETRY)
    out = []
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError(GEOMETRY)
        out.append([_fraction(point[0]), _fraction(point[1])])
    xs, ys = [p[0] for p in out], [p[1] for p in out]
    if max(xs) - min(xs) + EPSILON < MIN_SIDE or \
            max(ys) - min(ys) + EPSILON < MIN_SIDE:
        raise ValueError(GEOMETRY)
    return {"points": out}


def check_geometry(shape, geometry):
    """The canonical geometry of a shape, else ValueError(GEOMETRY)."""
    if shape == "polygon":
        return _polygon(geometry)
    return _rect(geometry)


def _chart(value, kind):
    """None, or the chart as chart.clean answers it for a box of `kind`;
    its refusal's own sentence after "Not saved: "."""
    if value is None:
        return None
    if not isinstance(value, dict) or not set(value) <= CHART_KEYS:
        raise ValueError(REFUSED)
    try:
        return chart.clean(value, {"kind": kind, "twin_of": None})
    except chart.Invalid as refusal:
        raise ValueError(CHART + refusal.sentence) from None


def _box(box):
    """The canonical box, else ValueError(sentence)."""
    if not isinstance(box, dict) or not BOX_NEEDED <= set(box) <= BOX_KEYS:
        raise ValueError(REFUSED)
    shape, kind = box["shape"], box.get("kind", "box")
    if not _whole(box["id"], 1, ID_MAX) or \
            not _whole(box["page"], 1, PAGE_MAX) or \
            not _whole(box["number"], 1, NUMBER_MAX) or \
            not isinstance(shape, str) or shape not in SHAPES or \
            not isinstance(kind, str) or kind not in KINDS:
        raise ValueError(REFUSED)
    out = {"id": box["id"], "page": box["page"], "shape": shape,
           "number": box["number"], "kind": kind,
           "geometry": check_geometry(shape, box["geometry"])}
    for name, cap in TEXT_MAX.items():
        text = box.get(name, "")
        if not isinstance(text, str):
            raise ValueError(REFUSED)
        if len(text) > cap:
            raise ValueError(TOO_LONG)
        out[name] = text
    out["chart"] = _chart(box.get("chart"), kind)
    return out


def _file(value):
    if not isinstance(value, dict) or not set(value) <= set(FILE_DEFAULTS):
        raise ValueError(REFUSED)
    out = dict(FILE_DEFAULTS)
    out.update(value)
    if not isinstance(out["beside"], bool):
        raise ValueError(REFUSED)
    return out


def check_state(obj):
    """The canonical state of `obj` (parsed JSON), else ValueError with a
    sentence. `next` is raised past the highest id."""
    if not isinstance(obj, dict) or not {"v", "next", "boxes"} <= set(obj) \
            or not set(obj) <= STATE_KEYS:
        raise ValueError(REFUSED)
    if type(obj["v"]) is not int or obj["v"] != 1 or \
            not _whole(obj["next"], 1, ID_MAX + 1) or \
            not isinstance(obj["boxes"], list):
        raise ValueError(REFUSED)
    if len(obj["boxes"]) > MAX_BOXES:
        raise ValueError(TOO_MANY)
    try:
        if len(dumps(obj)) > MAX_CHARS:
            raise ValueError(TOO_LARGE)
    except (TypeError, RecursionError):
        raise ValueError(REFUSED) from None
    boxes = [_box(box) for box in obj["boxes"]]
    ids = [box["id"] for box in boxes]
    if len(ids) != len(set(ids)):
        raise ValueError(TWICE)
    top = max(ids) + 1 if ids else 1
    return {"v": 1, "next": max(obj["next"], top), "boxes": boxes,
            "file": _file(obj.get("file", {}))}


def _stored(row):
    """The stored state as written (checked when it was saved); an
    unreadable text reads as the empty state."""
    try:
        value = json.loads(row["data"])
    except (ValueError, RecursionError):
        value = None
    return value if isinstance(value, dict) else empty()


def get_state(db, document_id):
    """(rev, state) of a document: its row, or (0, the empty state) when
    nothing was saved yet."""
    row = db.one(_ROW, (document_id,))
    if row is not None:
        return row["rev"], _stored(row)
    return 0, empty()


def get_rev(db, document_id):
    """The stored revision of a document's state (0 when nothing was
    saved yet), without reading the state itself."""
    row = db.one("SELECT rev FROM pemacs_files WHERE document = ?",
                 (document_id,))
    return 0 if row is None else row["rev"]


def save_state(db, document_id, rev, value, now_text):
    """Stores the checked state when `rev` is the stored revision (0 for a
    file without a row); returns the new revision. Conflict(rev, state)
    on a stale one; nothing is stored then."""
    if not _whole(rev, 0, 2 ** 53):
        raise ValueError(REFUSED)
    clean = dumps(check_state(value))
    try:
        with db.write() as tx:
            row = tx.execute(_ROW, (document_id,)).fetchone()
            if row is None:
                if rev != 0:
                    raise Conflict(0, empty())
                tx.execute(_INSERT, (document_id, clean, now_text))
                return 1
            if row["rev"] != rev:
                raise Conflict(row["rev"], _stored(row))
            tx.execute(_UPDATE, (clean, rev + 1, now_text, document_id))
    except sqlite3.IntegrityError:
        raise NotFound() from None
    return rev + 1
