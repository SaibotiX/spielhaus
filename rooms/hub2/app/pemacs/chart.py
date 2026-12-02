# rooms/hub2/app/pemacs/chart.py — the check of a Pemacs chart box's data
# (state.py calls clean() for every box that carries a chart). clean(text,
# box) answers the canonical dict of the chart's JSON (version 1: kind,
# frame, categories, series, unit, unit_text, bars' orientation and signed,
# a pie's inner, base, ask; anything else dropped) or raises Invalid(
# FIELDS[key], SENTENCES[key]) through _refuse; the frame's points are
# unrotated page fractions at 4 decimals. dumps() is the canonical text. A
# text nested too deep for the parser and an integer too large for a float
# are refused as unreadable and as no number, never a 500. Nothing here
# touches the database; every value is checked, nothing logged.

import json
import math
import unicodedata


KINDS = ("pie", "bars", "lines")
UNITS = ("percent", "count", "currency", "other")
ORIENTATIONS = ("vertical", "horizontal")
CAPS = {"series": 12, "points": 120, "sectors": 20, "name": 60, "unit": 20,
        "chars": 20000}
ASKS = {"pie": ("taps", "typed"), "bars": ("drag", "typed", "ranks"),
        "lines": ("taps", "draw", "typed")}
VALUE_MAX = 1e12
INNER_MAX = 0.9
LEVEL = 0.0001                     # a known point level with the origin
VERSION = 1

SENTENCES = {
    "data": "The chart is not readable.", "large": "The chart is too large.",
    "kind": "Only a plain box can carry a chart.",
    "frame": "Mark the chart on the page first.",
    "sectors": "At most 20 sectors.", "series": "At most 12 series.",
    "points": "At most 120 points.",
    "name": "A name has at most 60 characters.",
    "number": "A value is not a number.",
    "signed": "Tick 'Values may be negative' for a value below zero.",
    "pie": "A pie's values cannot be below zero.",
    "zero": "The known value must not be zero.",
    "unit": "The unit is not known.", "ask": "Choose how the chart is asked.",
    "convert": "Remove the chart first.",
}
FIELDS = {"data": "data", "large": "data", "kind": "kind", "frame": "frame",
          "sectors": "categories", "points": "categories",
          "name": "categories", "series": "series", "number": "series",
          "signed": "series", "pie": "series", "zero": "known",
          "unit": "unit_text", "ask": "ask", "convert": "kind"}



class Invalid(Exception):
    """A refused chart: `field` names the form field, `sentence` the words."""

    def __init__(self, field, sentence):
        self.field, self.sentence = field, sentence
        super().__init__(sentence)


def r4(value):
    """A page fraction at four decimals (never -0.0)."""
    return round(value, 4) + 0.0


def _refuse(key):
    """Raise the refusal `key` with its field and its own sentence."""
    raise Invalid(FIELDS[key], SENTENCES[key])


def dumps(data):
    """The canonical text of a cleaned chart."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _parsed(text):
    """The stored text as a dict, or None for an unreadable one."""
    try:
        value = json.loads(text) if isinstance(text, str) else None
    except (ValueError, RecursionError):      # a text nested too deep: unreadable
        return None
    return value if isinstance(value, dict) else None


# --- the cleaner ----------------------------------------------------------------

def _is_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:                       # an int past any float
        return False


def _value(value, key="number"):
    """A finite number within ±VALUE_MAX, else the refusal `key`."""
    if not _is_number(value) or abs(value) > VALUE_MAX:
        _refuse(key)
    return value


def _words(value, low, high, key):
    """A name or a word: normalised, white space folded, low–high
    characters."""
    if not isinstance(value, str):
        _refuse(key)
    value = " ".join(unicodedata.normalize("NFC", value).split())
    if not low <= len(value) <= high:
        _refuse(key)
    return value


def _point(value):
    """[x, y] of two page fractions 0–1 at 4 decimals, else `frame`."""
    if not isinstance(value, (list, tuple)) or len(value) != 2 or \
            not all(_is_number(v) and 0 <= v <= 1 for v in value):
        _refuse("frame")
    return [r4(float(value[0])), r4(float(value[1]))]


def _reference(value):
    """{at, value}: a point and the value the user typed for it."""
    if not isinstance(value, dict) or not _is_number(value.get("value")) or \
            abs(value["value"]) > VALUE_MAX:
        _refuse("frame")
    return {"at": _point(value.get("at")), "value": value["value"]}


def _frame(frame, kind, orientation):
    """The frame per kind; unknown members (`axis`) dropped."""
    if not isinstance(frame, dict):
        _refuse("frame")
    if kind == "pie":
        return {name: _point(frame.get(name))
                for name in ("centre", "rim", "start")}
    if kind == "bars":
        known = _reference(frame.get("known"))
        out = {"origin": _point(frame.get("origin")), "known": known,
               "first": _point(frame.get("first")),
               "last": _point(frame.get("last"))}
        if known["value"] == 0:
            _refuse("zero")
        axis = 1 if orientation == "vertical" else 0
        if abs(known["at"][axis] - out["origin"][axis]) <= LEVEL + 1e-9:
            _refuse("frame")
        return out
    xs, ys = frame.get("x"), frame.get("y")
    if not isinstance(xs, list) or len(xs) != 2 or \
            not isinstance(ys, list) or len(ys) != 2:
        _refuse("frame")
    y = [_reference(ref) for ref in ys]
    if y[0]["value"] == y[1]["value"]:
        _refuse("frame")
    return {"x": [_point(p) for p in xs], "y": y}


def _categories(value, kind):
    if not isinstance(value, list):
        _refuse("data")
    if kind == "pie" and len(value) > CAPS["sectors"]:
        _refuse("sectors")
    if len(value) > CAPS["points"]:
        _refuse("points")
    return [_words(name, 1, CAPS["name"], "name") for name in value]


def _one_series(item, j, count, kind, signed):
    if not isinstance(item, dict):
        _refuse("data")
    name = _words(item.get("name") or "", 0, CAPS["name"], "name")
    colour = j % 12 + 1 if item.get("colour") is None else item["colour"]
    if isinstance(colour, bool) or not isinstance(colour, int) or \
            not 1 <= colour <= 12:
        _refuse("data")
    values = item.get("values")
    if not isinstance(values, list) or len(values) != count:
        _refuse("data")
    kept = [None if v is None else _value(v) for v in values]
    if any(v is not None and v < 0 for v in kept):
        if kind == "pie":
            _refuse("pie")
        if kind == "bars" and not signed:
            _refuse("signed")
    return {"name": name, "colour": colour, "values": kept}


def _series(value, count, kind, signed):
    if not isinstance(value, list) or not value:
        _refuse("data")
    if len(value) > CAPS["series"] or (kind == "pie" and len(value) > 1):
        _refuse("series")
    return [_one_series(item, j, count, kind, signed)
            for j, item in enumerate(value)]


def _choice(value, choices, default, key):
    if value is None:
        return default
    if value not in choices:
        _refuse(key)
    return value


def _source(text):
    if isinstance(text, str) and len(text) > CAPS["chars"]:
        _refuse("large")
    found = text if isinstance(text, dict) else _parsed(text)
    if found is None:
        _refuse("data")
    return found


def clean(text, box):
    """The canonical chart dict of `text` (a str or a dict) for `box`
    (its row or dict: `kind`, `twin_of`); see the header."""
    box = dict(box)
    if box.get("kind") != "box" or box.get("twin_of") is not None:
        _refuse("kind")
    data = _source(text)
    kind = data.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        _refuse("data")
    unit = _choice(data.get("unit"), UNITS, "count", "unit")
    unit_text = _words(data.get("unit_text") or "", 0, CAPS["unit"], "unit")
    out = {"version": VERSION, "kind": kind, "unit": unit,
           "unit_text": unit_text if unit == "other" else ""}
    orientation, signed = "vertical", False
    if kind == "bars":
        orientation = _choice(data.get("orientation"), ORIENTATIONS,
                              "vertical", "data")
        signed = False if data.get("signed") is None else data["signed"]
        if not isinstance(signed, bool):
            _refuse("data")
        out.update(orientation=orientation, signed=signed)
    if kind == "pie":
        inner = data.get("inner") or 0
        if not _is_number(inner) or not 0 <= inner <= INNER_MAX:
            _refuse("data")
        out["inner"] = r4(float(inner))
    base = data.get("base")
    out["base"] = None if base is None else _value(base)
    out["categories"] = _categories(data.get("categories"), kind)
    out["series"] = _series(data.get("series"), len(out["categories"]),
                            kind, signed)
    out["frame"] = _frame(data.get("frame"), kind, orientation)
    out["ask"] = _choice(data.get("ask"), ASKS[kind], ASKS[kind][0], "ask")
    if len(dumps(out)) > CAPS["chars"]:
        _refuse("large")
    return out
