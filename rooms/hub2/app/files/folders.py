# rooms/hub2/app/files/folders.py — the folder tree of the file browser.
#
# A folder has a parent (NULL: it sits at the root) and a name that is
# unique among its siblings (a unique index on (ifnull(parent, 0), name),
# so the root counts as one parent). Names are normalised text, 1 to 80
# characters, without a slash or a control character, never "." or "..";
# the tree goes at most eight levels deep. Siblings keep the user's order
# in `position` (a new or moved folder takes max + 10 among its new
# siblings). A folder never moves into itself or a folder inside it. A
# folder that holds something is deleted only with `recursive`, which
# takes every folder, document, version and unused stored file below it in
# one transaction. Readers take the database; writers take the app (its
# database, data directory and clock). Every statement is a literal with
# placeholders.

import re

from core import db as dbmod
from files import storedfiles

NAME_MAX = 80
DEPTH_MAX = 8
SEPARATOR = " / "

SENTENCES = {
    "empty": "Give the folder a name.",
    "long": "A folder name may be at most 80 characters.",
    "bad": "A folder name cannot contain a slash or a control character, "
           "and cannot be . or ..",
    "deep": "Folders go at most eight levels deep.",
    "gone": "That folder no longer exists.",
    "exists": "There is a folder of that name here already.",
    "inside": "A folder cannot go inside itself or a folder inside it.",
    "holds": "The folder still holds files or folders.",
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_RUNS = re.compile(r"([0-9]+)")


class Invalid(ValueError):
    """A refused folder value; `sentence` is for the user."""

    def __init__(self, sentence, key=""):
        super().__init__(sentence)
        self.sentence = sentence
        self.key = key


def _refuse(key):
    raise Invalid(SENTENCES[key], key)


def _now(app):
    return dbmod.utc_now_text(app.wall_clock())


def clean_name(text):
    """A folder name from what was typed: normalised, spaces trimmed and
    runs of white space made one space; Invalid when empty, longer than 80
    characters, holding a slash or a control character, or "." / ".."."""
    text = storedfiles.nfc(text)
    if _CONTROL.search(text) or "/" in text or "\\" in text:
        _refuse("bad")
    text = " ".join(text.split())
    if not text:
        _refuse("empty")
    if len(text) > NAME_MAX:
        _refuse("long")
    if text in (".", ".."):
        _refuse("bad")
    return text


def natural_key(name):
    """Natural order without case: "Part 2" before "Part 10"."""
    runs = _RUNS.split(storedfiles.fold(name))
    return tuple((1, int(run), "") if n % 2 else (0, 0, run)
                 for n, run in enumerate(runs))


# --- reading -------------------------------------------------------------------

def get(db, folder_id):
    """The folder's row as a dict, or None."""
    if folder_id is None:
        return None
    row = db.one("SELECT * FROM folders WHERE id = ?", (folder_id,))
    return None if row is None else dict(row)


def children(db, parent):
    """The folders directly inside `parent` (None: the root), in the
    user's order (position, then natural name, then id)."""
    rows = db.dicts("SELECT * FROM folders WHERE ifnull(parent, 0) = "
                    "ifnull(?, 0)", (parent,))
    rows.sort(key=lambda r: (r["position"], natural_key(r["name"]), r["id"]))
    return rows


def _chain(lookup, folder_id):
    """The rows from the root down to `folder_id` through `lookup(id)`;
    [] when it is gone. Bounded, so a broken row can never loop."""
    found = []
    current = folder_id
    for _step in range(DEPTH_MAX + 2):
        if current is None:
            break
        row = lookup(current)
        if row is None:
            return []
        found.append(row)
        current = row["parent"]
    found.reverse()
    return found


def chain(db, folder_id):
    """The folders from the top down to `folder_id` (dicts); [] when it
    is gone (the breadcrumbs)."""
    return _chain(lambda i: get(db, i), folder_id)


def path(db, folder_id):
    """The names from the top down to the folder; [] for the root or a
    gone folder."""
    return [row["name"] for row in chain(db, folder_id)]


def path_text(db, folder_id):
    """"A / B"; "" for the root."""
    return SEPARATOR.join(path(db, folder_id))


def find(db, names, parent=None):
    """The id of the folder at `names` below `parent`, or None. Names are
    compared normalised."""
    current = parent
    for name in names:
        row = db.one("SELECT id FROM folders WHERE ifnull(parent, 0) = "
                     "ifnull(?, 0) AND name = ?",
                     (current, storedfiles.nfc(name).strip()))
        if row is None:
            return None
        current = row["id"]
    return current


def all_paths(db):
    """Every folder as (id, "A / B"), in tree order (a folder's own
    folders follow it, siblings in the user's order)."""
    rows = db.dicts("SELECT * FROM folders")
    by_parent = {}
    for row in rows:
        by_parent.setdefault(row["parent"], []).append(row)
    for members in by_parent.values():
        members.sort(key=lambda r: (r["position"], natural_key(r["name"]),
                                    r["id"]))
    found = []

    def walk(parent, prefix, level):
        if level > DEPTH_MAX:
            return
        for row in by_parent.get(parent, []):
            text = prefix + SEPARATOR + row["name"] if prefix else row["name"]
            found.append((row["id"], text))
            walk(row["id"], text, level + 1)

    walk(None, "", 1)
    return found


def subtree_ids(db, folder_id):
    """The folder and every folder below it (ids, the folder first)."""
    return _subtree_tx(db, folder_id)


def _subtree_tx(tx, folder_id):
    """`tx` is a write transaction or the database: both execute()-like
    readers are accepted through _rows."""
    found = [folder_id]
    frontier = [folder_id]
    for _level in range(DEPTH_MAX + 1):
        nxt = []
        for parent in frontier:
            nxt += [r["id"] for r in _rows(tx, "SELECT id FROM folders WHERE "
                                           "parent = ?", (parent,))]
        if not nxt:
            break
        found += nxt
        frontier = nxt
    return found


def _rows(source, sql, params):
    if hasattr(source, "rows"):
        return source.rows(sql, params)
    return source.execute(sql, params).fetchall()


def _depth_tx(tx, folder_id):
    """How deep the folder sits (1 at the top); 0 for the root."""
    return len(_chain(lambda i: tx.execute(
        "SELECT id, parent FROM folders WHERE id = ?", (i,)).fetchone(),
        folder_id))


def _height_tx(tx, folder_id):
    """How many levels the folder and its subtree take (1: no folder
    inside)."""
    height, frontier = 1, [folder_id]
    for _level in range(DEPTH_MAX + 1):
        nxt = []
        for parent in frontier:
            nxt += [r["id"] for r in tx.execute(
                "SELECT id FROM folders WHERE parent = ?",
                (parent,)).fetchall()]
        if not nxt:
            break
        height += 1
        frontier = nxt
    return height


def holds(db, folder_id):
    """(files, folders) directly inside a folder."""
    files = db.one("SELECT count(*) AS n FROM documents WHERE folder = ?",
                   (folder_id,))["n"]
    inside = db.one("SELECT count(*) AS n FROM folders WHERE parent = ?",
                    (folder_id,))["n"]
    return files, inside


def subtree_counts(db, folder_id):
    """(files, folders) anywhere below a folder (what a delete takes)."""
    ids = subtree_ids(db, folder_id)
    files = 0
    for one in ids:
        files += db.one("SELECT count(*) AS n FROM documents WHERE "
                        "folder = ?", (one,))["n"]
    return files, len(ids) - 1


# --- writing -------------------------------------------------------------------

def _exists_tx(tx, folder_id):
    if folder_id is None:
        return True
    return tx.execute("SELECT 1 FROM folders WHERE id = ?",
                      (folder_id,)).fetchone() is not None


def _sibling_tx(tx, parent, name):
    return tx.execute("SELECT id FROM folders WHERE ifnull(parent, 0) = "
                      "ifnull(?, 0) AND name = ?", (parent, name)).fetchone()


def _insert_tx(tx, parent, name, now_text):
    return tx.execute(
        "INSERT INTO folders (parent, name, position, created) VALUES "
        "(?, ?, (SELECT ifnull(max(position), 0) + 10 FROM folders WHERE "
        "ifnull(parent, 0) = ifnull(?, 0)), ?)",
        (parent, name, parent, now_text)).lastrowid


def ensure_tx(tx, names, parent, now_text):
    """Inside a write transaction: the id of the folder at `names` below
    `parent`, making what is missing from the top down. Names are cleaned
    here (Invalid for a refused one or a ninth level)."""
    cleaned = [clean_name(name) for name in names]
    if not _exists_tx(tx, parent):
        _refuse("gone")
    if _depth_tx(tx, parent) + len(cleaned) > DEPTH_MAX:
        _refuse("deep")
    current = parent
    for name in cleaned:
        row = _sibling_tx(tx, current, name)
        current = row["id"] if row is not None else \
            _insert_tx(tx, current, name, now_text)
    return current


def ensure(app, names, parent=None):
    """The id of the folder at `names` (a list of names) below `parent`
    (None: the root), made with every missing folder above it. An empty
    list is `parent` itself. Raises Invalid."""
    with app.db.write() as tx:
        return ensure_tx(tx, list(names), parent, _now(app))


def create(app, parent, name):
    """A new folder `name` inside `parent` (None: the root); its id.
    Raises Invalid when the name is refused, taken there, the parent is
    gone or it would be a ninth level."""
    name = clean_name(name)
    with app.db.write() as tx:
        if not _exists_tx(tx, parent):
            _refuse("gone")
        if _depth_tx(tx, parent) + 1 > DEPTH_MAX:
            _refuse("deep")
        if _sibling_tx(tx, parent, name) is not None:
            _refuse("exists")
        return _insert_tx(tx, parent, name, _now(app))


def rename(app, folder_id, name):
    """A new name; Invalid when refused or taken beside it."""
    name = clean_name(name)
    with app.db.write() as tx:
        row = tx.execute("SELECT parent, name FROM folders WHERE id = ?",
                         (folder_id,)).fetchone()
        if row is None:
            _refuse("gone")
        if row["name"] == name:
            return
        taken = _sibling_tx(tx, row["parent"], name)
        if taken is not None and taken["id"] != folder_id:
            _refuse("exists")
        tx.execute("UPDATE folders SET name = ? WHERE id = ?",
                   (name, folder_id))


def move_tx(tx, folder_id, parent):
    """Inside a write transaction: the folder (with everything inside it)
    into `parent` (None: the root), last among its new siblings."""
    row = tx.execute("SELECT parent, name FROM folders WHERE id = ?",
                     (folder_id,)).fetchone()
    if row is None:
        _refuse("gone")
    if not _exists_tx(tx, parent):
        _refuse("gone")
    if row["parent"] == parent:
        return
    if parent is not None and parent in _subtree_tx(tx, folder_id):
        _refuse("inside")
    if _depth_tx(tx, parent) + _height_tx(tx, folder_id) > DEPTH_MAX:
        _refuse("deep")
    if _sibling_tx(tx, parent, row["name"]) is not None:
        _refuse("exists")
    tx.execute("UPDATE folders SET parent = ?, position = (SELECT "
               "ifnull(max(position), 0) + 10 FROM folders WHERE "
               "ifnull(parent, 0) = ifnull(?, 0)) WHERE id = ?",
               (parent, parent, folder_id))


def move(app, folder_id, parent):
    """Move the folder into `parent` (None: the root); never into itself
    or its own subtree. Raises Invalid."""
    with app.db.write() as tx:
        move_tx(tx, folder_id, parent)


def delete_tx(tx, data_dir, folder_id, recursive=False):
    """Inside a write transaction: the folder; with `recursive` also every
    folder, document and version below it, unlinking each stored file no
    version names any more. Returns the stored-file pairs it looked at."""
    if tx.execute("SELECT 1 FROM folders WHERE id = ?",
                  (folder_id,)).fetchone() is None:
        _refuse("gone")
    ids = _subtree_tx(tx, folder_id)
    has_files = any(tx.execute("SELECT 1 FROM documents WHERE folder = ? "
                               "LIMIT 1", (one,)).fetchone() for one in ids)
    if (len(ids) > 1 or has_files) and not recursive:
        _refuse("holds")
    pairs = set()
    for one in ids:
        for row in tx.execute("SELECT v.sha256, v.ext FROM document_versions "
                              "v JOIN documents d ON d.id = v.document WHERE "
                              "d.folder = ?", (one,)).fetchall():
            pairs.add((row["sha256"], row["ext"]))
        tx.execute("DELETE FROM documents WHERE folder = ?", (one,))
    for one in reversed(ids):            # the deepest first (RESTRICT)
        tx.execute("DELETE FROM folders WHERE id = ?", (one,))
    storedfiles.drop_unreferenced_tx(tx, data_dir, pairs)
    return pairs


def delete(app, folder_id, recursive=False):
    """Delete a folder: an empty one always, one that holds something only
    with `recursive` (then everything below it goes too). Raises
    Invalid."""
    with app.db.write() as tx:
        pairs = delete_tx(tx, app.data_dir, folder_id, recursive)
    if pairs:
        app.db.checkpoint()
