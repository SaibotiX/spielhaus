# rooms/hub2/app/ai/ops_pdf.py — the PDF ops of the AI link, open to both
# kinds of session (a pdf session only on its own PDF, agent.Ctx.doc_id):
# the PDF's facts, its bytes, a changed PDF saved as its newest version, a
# new file beside it, and its Pemacs boxes listed, added, changed and
# removed.
# Boxes are the viewer's (pemacs/state.py): {id, page, shape rect|ellipse|
# polygon, geometry {l,t,w,h} or {points}, number, kind box|text,
# question, answer, hint, chart}. Every change reads the stored state,
# changes it, checks it whole (state.check_state) and saves it on the
# revision it read; when the viewer saved in between (Conflict) it starts
# again, at most three times. New boxes get ids from the state's `next`.
# A new box without "number" opens a group of its own (the highest number
# + 1); boxes of one call that share a "group" label share one new number.

import copy

from core import db as dbmod
from pemacs import state

from ai import ops_files
from ai.opkit import Op, Refused

TRIES = 3
BOXES_MAX = 500
GROUP_MAX = 40
ID_MAX = 10 ** 12
ADD_KEYS = frozenset(("page", "shape", "geometry", "kind", "question",
                      "answer", "hint", "number", "group"))
CHANGE_KEYS = frozenset(("id", "page", "shape", "geometry", "kind",
                         "question", "answer", "hint", "number"))


def document(ctx, doc_id):
    """The PDF's document row; Refused when it is gone or not a PDF."""
    row = ops_files.doc_row(ctx, doc_id)
    if row["ext"] != "pdf":
        raise Refused("not_pdf", "File %d is not a PDF." % doc_id)
    return row


def _pdf(ctx):
    doc_id = ctx.doc_id()
    return doc_id, document(ctx, doc_id)


def info(ctx):
    doc_id, row = _pdf(ctx)
    rev, current = state.get_state(ctx.app.db, doc_id)
    out = ops_files.info_of(ctx, row)
    out.update(rev=rev, boxes=len(current.get("boxes", [])),
               pages_with_boxes=sorted({b["page"] for b in
                                        current.get("boxes", [])}))
    return out


def get(ctx):
    doc_id, _row = _pdf(ctx)
    number = ctx.args.whole("version", 1, ID_MAX, required=False)
    return ops_files.file_answer(ctx, doc_id, number)


def version(ctx):
    doc_id, _row = _pdf(ctx)
    not_pdf = Refused("not_pdf", "The file is not a PDF; nothing was "
                      "stored.", 415)
    try:
        received = ops_files.receive(ctx, "changed.pdf")
    except Refused:
        raise not_pdf from None
    if received.kind.ext != "pdf":
        ops_files.discard(received)
        raise not_pdf
    return ops_files.new_version(ctx, doc_id, received)


def beside(ctx):
    _doc_id, row = _pdf(ctx)
    name = ctx.args.text("name", 255)
    title = ctx.args.text("title", 200, required=False)
    received = ops_files.receive(ctx, name)
    return ops_files.store(ctx, received, row["folder"], title, "both")


# --- boxes -----------------------------------------------------------------------

def _change(ctx, doc_id, mutate):
    """Read, change (mutate(state) -> result dict), check and save the
    state; again on a Conflict, at most TRIES times."""
    db = ctx.app.db
    for _attempt in range(TRIES):
        rev, current = state.get_state(db, doc_id)
        changed = copy.deepcopy(current)
        result = mutate(changed)
        try:
            clean = state.check_state(changed)
        except ValueError as error:
            raise Refused("bad_boxes", str(error)) from None
        try:
            result["rev"] = state.save_state(
                db, doc_id, rev, clean,
                dbmod.utc_now_text(ctx.app.wall_clock()))
        except state.Conflict:
            continue
        except state.NotFound:
            raise ops_files.gone() from None
        return result
    raise Refused("busy", "The boxes kept changing while saving; nothing "
                  "was stored. Try again.", 409)


def _bad_box(n, what):
    raise Refused("bad_args", "Box %d: %s; see `hub help boxes.add`."
                  % (n, what))


def _box_items(ctx, keys, n_keys_needed):
    items = ctx.args.items("boxes", BOXES_MAX)
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            _bad_box(n, "give each box as an object")
        unknown = [k for k in item if k not in keys]
        if unknown:
            _bad_box(n, "there is no key “%s”" % unknown[0][:40])
        for name in n_keys_needed:
            if name not in item:
                _bad_box(n, "it needs “%s”" % name)
    return items


def _whole(n, item, name, high):
    value = item.get(name)
    if type(value) is not int or not 1 <= value <= high:
        _bad_box(n, "“%s” must be a whole number from 1 to %d" % (name, high))
    return value


def listing(ctx):
    doc_id, _row = _pdf(ctx)
    page = ctx.args.whole("page", 1, state.PAGE_MAX, required=False)
    rev, current = state.get_state(ctx.app.db, doc_id)
    boxes = [b for b in current.get("boxes", [])
             if page is None or b["page"] == page]
    return {"rev": rev, "next": current.get("next", 1), "boxes": boxes}


def add(ctx):
    doc_id, _row = _pdf(ctx)
    items = _box_items(ctx, ADD_KEYS, ("page", "geometry"))
    for n, item in enumerate(items, 1):
        _whole(n, item, "page", state.PAGE_MAX)
        if "number" in item:
            _whole(n, item, "number", state.NUMBER_MAX)
        label = item.get("group")
        if label is not None and (not isinstance(label, str) or
                                  not 0 < len(label) <= GROUP_MAX):
            _bad_box(n, "“group” must be a short text")

    def mutate(current):
        boxes = current["boxes"]
        next_id = max([current.get("next", 1)] + [b["id"] + 1 for b in boxes])
        top = max([0] + [b["number"] for b in boxes])
        groups, ids, numbers = {}, [], []
        for item in items:
            number = item.get("number")
            if number is None and item.get("group") in groups:
                number = groups[item["group"]]
            if number is None:
                top += 1
                number = top
                if item.get("group") is not None:
                    groups[item["group"]] = number
            box = {"id": next_id, "page": item["page"],
                   "shape": item.get("shape", "rect"),
                   "geometry": item["geometry"], "number": number,
                   "kind": item.get("kind", "box"),
                   "question": item.get("question", ""),
                   "answer": item.get("answer", ""),
                   "hint": item.get("hint", ""), "chart": None}
            boxes.append(box)
            ids.append(next_id)
            numbers.append(number)
            next_id += 1
            top = max(top, number)
        current["next"] = next_id
        return {"ids": ids, "numbers": numbers}

    return _change(ctx, doc_id, mutate)


def update(ctx):
    doc_id, _row = _pdf(ctx)
    items = _box_items(ctx, CHANGE_KEYS, ("id",))
    for n, item in enumerate(items, 1):
        _whole(n, item, "id", state.ID_MAX)

    def mutate(current):
        by_id = {b["id"]: b for b in current["boxes"]}
        for n, item in enumerate(items, 1):
            box = by_id.get(item["id"])
            if box is None:
                _bad_box(n, "there is no box with id %d" % item["id"])
            box.update({k: v for k, v in item.items() if k != "id"})
        return {"ids": [item["id"] for item in items]}

    return _change(ctx, doc_id, mutate)


def remove(ctx):
    doc_id, _row = _pdf(ctx)
    wanted = ctx.args.items("ids", BOXES_MAX)
    if any(type(i) is not int for i in wanted):
        raise Refused("bad_args", "“ids” must be a list of box ids.")

    def mutate(current):
        known = {b["id"] for b in current["boxes"]}
        current["boxes"] = [b for b in current["boxes"]
                            if b["id"] not in set(wanted)]
        return {"removed": sorted(known & set(wanted)),
                "missing": sorted(set(wanted) - known)}

    return _change(ctx, doc_id, mutate)


_ID = ("In a pdf session \"id\" may be left out: it is always this "
       "session's PDF.")
_GEOMETRY = ("Geometry is fractions 0..1 of the unrotated page, origin top "
             "left: {\"l\", \"t\", \"w\", \"h\"} for rect and ellipse, "
             "{\"points\": [[x, y], ...]} (3 to 100) for polygon; take them "
             "from `hub-pdf find`, `hub-pdf text` or a rendered page.")
_BOX = ("kind \"box\" (default) masks what lies under it: the hidden "
        "content is the answer, \"question\" is asked on tap; kind \"text\" "
        "is a question card whose answer is \"answer\". question at most "
        "500, answer 2000, hint 500 characters.")

OPS = [
    Op("pdf.info", info, '\'{"id": 12}\'', "The PDF's facts, versions, box "
       "count and box revision.", pdf=True, keys=("id",), details=[_ID]),
    Op("pdf.get", get, '\'{"id": 12}\'', "Save the PDF (or \"version\") to "
       "PATH.", pdf=True, mode="file", keys=("id", "version"),
       details=[_ID], example="hub pdf.get --out doc.pdf"),
    Op("pdf.version", version, '\'{"id": 12}\'', "PATH (a PDF) becomes the "
       "newest version of the PDF; the older ones stay in its history.",
       pdf=True, mode="upload", keys=("id",), details=[_ID],
       example="hub pdf.version --file new.pdf"),
    Op("pdf.beside", beside, '\'{"id": 12, "name": "summary.pdf", "title": '
       '"Summary"}\'', "Store PATH as a new file in the PDF's folder.",
       pdf=True, mode="upload", keys=("id", "name", "title"), details=[_ID],
       example="hub pdf.beside '{\"name\": \"cards.md\"}' --file cards.md"),
    Op("boxes.list", listing, '\'{"id": 12, "page": 3}\'', "The PDF's "
       "boxes (of one page when \"page\" is given), the revision and the "
       "next free id.", pdf=True, keys=("id", "page"), details=[_ID]),
    Op("boxes.add", add, '\'{"id": 12, "boxes": [{"page": 3, "geometry": '
       '{"l": 0.12, "t": 0.40, "w": 0.30, "h": 0.05}, "question": "Which '
       'part?"}]}\'', "Add boxes (at most 500 per call); answers their "
       "ids and numbers.", pdf=True, keys=("id", "boxes"),
       details=[_ID, "Per box: page, geometry (needed), shape (default "
                "rect), kind (default box), question, answer, hint, number, "
                "group.", _GEOMETRY, _BOX, "Boxes with the same number are "
                "one card. Without \"number\" each box opens a new card; "
                "boxes of one call with the same \"group\" label share "
                "one new number."]),
    Op("boxes.update", update, '\'{"id": 12, "boxes": [{"id": 7, '
       '"answer": "Part A"}]}\'', "Change the named keys of boxes by "
       "their id.", pdf=True, keys=("id", "boxes"),
       details=[_ID, "Keys: page, shape, geometry, kind, question, answer, "
                "hint, number.", _GEOMETRY]),
    Op("boxes.remove", remove, '\'{"id": 12, "ids": [7, 8]}\'',
       "Remove boxes by their id.", pdf=True, keys=("id", "ids"),
       details=[_ID]),
]
