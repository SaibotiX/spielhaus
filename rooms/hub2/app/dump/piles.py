# rooms/hub2/app/dump/piles.py — the rows of the dump import: a dump (one
# pile), its items (one per file) and the dates found in them. Readers
# take the database, writers the app (its database and clock). Every
# statement is a literal with placeholders.

import json

from core import db as dbmod
from core import pages

STATES = ("open", "planned", "applying", "done", "discarded")
LIVE = ("open", "planned", "applying")       # files may still change
ACTIONS = ("file", "calendar", "skip")
ITEMS_MAX = 1000
BYTES_MAX = 4 * 1000 * 1000 * 1000       # what one import may stage
REFUSED_KEPT = 200
NAME_MAX = 80

STATE_WORDS = {"open": "files coming in", "planned": "plan saved",
               "applying": "applying stopped half-way", "done": "done",
               "discarded": "discarded"}


class Gone(Exception):
    """No such dump or item (or it is no longer live)."""


def now_text(app):
    return dbmod.utc_now_text(app.wall_clock())


def _loads(text, default):
    try:
        value = json.loads(text) if text else default
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def _dump(row):
    found = dict(row)
    found["counts"] = _loads(found.get("counts"), {})
    return found


def _item(row):
    found = dict(row)
    found["ai"] = _loads(found.get("ai"), {}) if found.get("ai") else None
    found["result"] = _loads(found.get("result"), {})
    return found


# --- dumps -----------------------------------------------------------------------

def default_name(app):
    """"Import Mon 20 May 18:30" in the hub's wall time."""
    local = app.wall_clock().astimezone(app.tz)
    return "Import %s %s" % (pages.day_label(local.date()),
                             local.strftime("%H:%M"))


def create(app, *, name="", target="", keep=True, calendar=""):
    """A new open dump; its id."""
    now = now_text(app)
    name = " ".join(str(name or "").split())[:NAME_MAX] or default_name(app)
    with app.db.write() as tx:
        return tx.execute(
            "INSERT INTO dumps (name, state, target_folder, keep_folders, "
            "calendar, created, updated, counts) VALUES (?, 'open', ?, ?, ?, "
            "?, ?, '{}')", (name, target, 1 if keep else 0, calendar, now,
                            now)).lastrowid


def get(db, dump_id):
    row = db.one("SELECT * FROM dumps WHERE id = ?", (dump_id,))
    return None if row is None else _dump(row)


def live(db, dump_id):
    """The dump when files may still change (open, planned, applying);
    Gone otherwise."""
    found = get(db, dump_id)
    if found is None or found["state"] not in LIVE:
        raise Gone()
    return found


def listing(db):
    """Every dump, newest first, with its item counts."""
    rows = db.dicts(
        "SELECT d.*, (SELECT count(*) FROM dump_items WHERE dump = d.id) AS "
        "items, (SELECT count(*) FROM dump_items WHERE dump = d.id AND "
        "state = 'applied') AS applied FROM dumps d ORDER BY d.id DESC", ())
    for row in rows:
        row["counts"] = _loads(row.get("counts"), {})
    return rows


def update(app, dump_id, **values):
    """Change some of name, target_folder, keep_folders, calendar, state."""
    allowed = ("name", "target_folder", "keep_folders", "calendar", "state")
    now = now_text(app)
    with app.db.write() as tx:
        for key, value in values.items():
            if key not in allowed:
                raise ValueError(key)
            if key == "name":
                tx.execute("UPDATE dumps SET name = ? WHERE id = ?",
                           (value, dump_id))
            elif key == "target_folder":
                tx.execute("UPDATE dumps SET target_folder = ? WHERE id = ?",
                           (value, dump_id))
            elif key == "keep_folders":
                tx.execute("UPDATE dumps SET keep_folders = ? WHERE id = ?",
                           (1 if value else 0, dump_id))
            elif key == "calendar":
                tx.execute("UPDATE dumps SET calendar = ? WHERE id = ?",
                           (value, dump_id))
            else:
                if value not in STATES:
                    raise ValueError(value)
                tx.execute("UPDATE dumps SET state = ? WHERE id = ?",
                           (value, dump_id))
        tx.execute("UPDATE dumps SET updated = ? WHERE id = ?",
                   (now, dump_id))


def mark_planned(app, dump_id):
    """An open dump becomes planned (a saved plan or a proposal)."""
    with app.db.write() as tx:
        tx.execute("UPDATE dumps SET state = 'planned', updated = ? WHERE "
                   "id = ? AND state = 'open'", (now_text(app), dump_id))


def add_refused(app, dump_id, pairs):
    """Remember uploads the hub did not take: [(name, sentence)]."""
    if not pairs:
        return
    with app.db.write() as tx:
        row = tx.execute("SELECT counts FROM dumps WHERE id = ?",
                         (dump_id,)).fetchone()
        if row is None:
            return
        counts = _loads(row["counts"], {})
        kept = list(counts.get("refused", []))
        kept += [[str(n)[:300], str(s)[:300]] for n, s in pairs]
        counts["refused"] = kept[-REFUSED_KEPT:]
        tx.execute("UPDATE dumps SET counts = ?, updated = ? WHERE id = ?",
                   (json.dumps(counts, ensure_ascii=True), now_text(app),
                    dump_id))


def remove(app, dump_id):
    """The dump's rows go (its items and dates with it)."""
    with app.db.write() as tx:
        tx.execute("DELETE FROM dumps WHERE id = ?", (dump_id,))
    app.db.checkpoint()


# --- items -----------------------------------------------------------------------

def items(db, dump_id):
    """The dump's items in upload order."""
    return [_item(row) for row in db.rows(
        "SELECT * FROM dump_items WHERE dump = ? ORDER BY id", (dump_id,))]


def item(db, dump_id, item_id):
    row = db.one("SELECT * FROM dump_items WHERE id = ? AND dump = ?",
                 (item_id, dump_id))
    if row is None:
        raise Gone()
    return _item(row)


def count_items(db, dump_id):
    return db.one("SELECT count(*) AS n FROM dump_items WHERE dump = ?",
                  (dump_id,))["n"]


def total_size(db, dump_id):
    """The bytes the import's items take (its staging, roughly)."""
    return db.one("SELECT ifnull(sum(size), 0) AS n FROM dump_items WHERE "
                  "dump = ? AND state != 'applied'", (dump_id,))["n"]


def find_same(db, dump_id, sha256, relpath, name):
    """An item of the dump with the same content, folders and name (the
    same file sent twice), or None."""
    row = db.one("SELECT * FROM dump_items WHERE dump = ? AND sha256 = ? "
                 "AND relpath = ? AND name = ?",
                 (dump_id, sha256, relpath, name))
    return None if row is None else _item(row)


def add_item(app, dump_id, fields):
    """A new item row from `fields` (relpath, name, size, kind, storable,
    cal_kind, cal_entries, sha256, staged, folder_text, title, action);
    its id."""
    now = now_text(app)
    with app.db.write() as tx:
        new_id = tx.execute(
            "INSERT INTO dump_items (dump, relpath, name, size, kind, "
            "storable, cal_kind, cal_entries, sha256, staged, folder_text, "
            "title, action, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "?, ?, 'staged')",
            (dump_id, fields["relpath"], fields["name"], fields["size"],
             fields["kind"], 1 if fields["storable"] else 0,
             fields["cal_kind"], fields["cal_entries"], fields["sha256"],
             fields["staged"], fields["folder_text"], fields["title"],
             fields["action"])).lastrowid
        tx.execute("UPDATE dumps SET updated = ? WHERE id = ?",
                   (now, dump_id))
    return new_id


def set_plan(tx, item_id, *, folder_text=None, title=None, action=None):
    """Inside a write transaction: the plan fields given (None: kept); a
    row not yet applied becomes planned."""
    if folder_text is not None:
        tx.execute("UPDATE dump_items SET folder_text = ? WHERE id = ? AND "
                   "state != 'applied'", (folder_text, item_id))
    if title is not None:
        tx.execute("UPDATE dump_items SET title = ? WHERE id = ? AND "
                   "state != 'applied'", (title, item_id))
    if action is not None:
        tx.execute("UPDATE dump_items SET action = ? WHERE id = ? AND "
                   "state != 'applied'", (action, item_id))
    tx.execute("UPDATE dump_items SET state = 'planned' WHERE id = ? AND "
               "state = 'staged'", (item_id,))


def set_ai(tx, item_id, answer):
    tx.execute("UPDATE dump_items SET ai = ? WHERE id = ?",
               (json.dumps(answer, ensure_ascii=True), item_id))


def mark_applied(app, item_id, result):
    with app.db.write() as tx:
        tx.execute("UPDATE dump_items SET state = 'applied', error = '', "
                   "result = ? WHERE id = ?",
                   (json.dumps(result, ensure_ascii=True), item_id))


def mark_failed(app, item_id, sentence):
    with app.db.write() as tx:
        tx.execute("UPDATE dump_items SET state = 'failed', error = ? WHERE "
                   "id = ? AND state != 'applied'", (sentence[:500], item_id))


# --- dates -----------------------------------------------------------------------

def dates(db, dump_id):
    """{item id: [date dicts]} of the dump, by day and start."""
    found = {}
    for row in db.dicts(
            "SELECT t.* FROM dump_dates t JOIN dump_items i ON i.id = t.item "
            "WHERE i.dump = ? ORDER BY t.item, t.day, t.start, t.id",
            (dump_id,)):
        found.setdefault(row["item"], []).append(row)
    return found


def date_ids(db, dump_id):
    """{date id: item id} of the dump."""
    return {row["id"]: row["item"] for row in db.rows(
        "SELECT t.id, t.item FROM dump_dates t JOIN dump_items i ON "
        "i.id = t.item WHERE i.dump = ?", (dump_id,))}


def replace_dates(tx, item_id, rows):
    """Inside a write transaction: the item's dates become `rows`."""
    tx.execute("DELETE FROM dump_dates WHERE item = ?", (item_id,))
    for row in rows:
        tx.execute("INSERT INTO dump_dates (item, title, day, start, "
                   "\"end\", all_day, place, notes, chosen) VALUES (?, ?, ?, "
                   "?, ?, ?, ?, ?, 1)",
                   (item_id, row["title"], row["day"], row["start"],
                    row["end"], 0 if row["start"] else 1, row["place"],
                    row.get("notes", "")))


def set_date(tx, date_id, *, chosen, title, day, start, end):
    tx.execute("UPDATE dump_dates SET chosen = ?, title = ?, day = ?, "
               "start = ?, \"end\" = ?, all_day = ? WHERE id = ?",
               (1 if chosen else 0, title, day, start, end,
                0 if start else 1, date_id))


def set_date_uid(app, date_id, uid):
    with app.db.write() as tx:
        tx.execute("UPDATE dump_dates SET uid = ? WHERE id = ?",
                   (uid, date_id))
