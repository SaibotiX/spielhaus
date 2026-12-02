# rooms/hub2/app/files/folderroutes.py — the browser's pages and the
# writes on folders and on several items: new folder, rename, delete, the
# order (drag and Move up/down), and the bulk route that moves or deletes
# a set of files and folders.
#
# A folder that holds something is deleted only with `recursive=1` and the
# hub password (checked here, since an empty folder needs none). The bulk
# route takes items "d<id>" (a file) and "f<id>" (a folder): action=move
# with `to` (a folder id, empty: the root) moves them all in one
# transaction (a folder never into itself or below itself); action=delete
# asks for the password once and deletes them all, folders with everything
# inside, in one transaction. The order route takes kind (doc or folder),
# id, into (a folder id, empty: the root) and before (a sibling's id,
# empty: the end): the item goes into that folder before that sibling and
# the siblings are renumbered 10, 20, …; a script that asks for JSON gets
# {ok, order} or {ok: false, sentence}, a form a redirect. Every write
# answers a redirect to the form's checked `back` with a done or refused
# key.

from core import routing, web
from files import browse, common, documents, folders

FOLDER = r"/hub/files/folder/(?P<id>[0-9]{1,12})"


def root_page(req):
    return web.html(browse.page(req, None))


def folder_page(req):
    return web.html(browse.page(req, int(req.params["id"])))


def move_page(req):
    return browse.move_page(req)


def folder_create(req):
    form = req.form()
    try:
        parent = common.parse_id(common.first(form, "parent"))
    except ValueError:
        return common.return_to(form, "/hub/files", refused="gone")
    default = common.folder_url(parent)
    try:
        made = folders.create(req.app, parent, common.first(form, "name"))
    except folders.Invalid as invalid:
        return common.return_to(form, default, refused=invalid.key or "form")
    return common.back_to(made, done="folder")


def folder_rename(req):
    form = req.form()
    folder_id = int(req.params["id"])
    found = folders.get(req.app.db, folder_id)
    default = common.folder_url(found["parent"] if found else None)
    try:
        folders.rename(req.app, folder_id, common.first(form, "name"))
    except folders.Invalid as invalid:
        return common.return_to(form, default, refused=invalid.key or "form")
    return common.return_to(form, default, done="renamed")


def folder_delete(req):
    """An empty folder at once; one that holds something with
    recursive=1 and the hub password."""
    form = req.form()
    folder_id = int(req.params["id"])
    found = folders.get(req.app.db, folder_id)
    if found is None:
        return common.return_to(form, "/hub/files", refused="gone")
    recursive = common.first(form, "recursive") == "1"
    if any(folders.holds(req.app.db, folder_id)):
        if not recursive:
            return common.return_to(form, common.folder_url(folder_id),
                                    refused="holds")
        common.check_password(req, form)
    default = common.folder_url(found["parent"])
    try:
        folders.delete(req.app, folder_id, recursive=recursive)
    except folders.Invalid as invalid:
        return common.return_to(form, default, refused=invalid.key or "form")
    if folder_id in _folders_in(common.first(form, "back")):
        form = {}                       # its own page (or one inside) is gone
    return common.return_to(form, default, done="deleted")


def _folders_in(address):
    """The folder id a browser address shows ([] for anything else)."""
    prefix = "/hub/files/folder/"
    if not address.startswith(prefix):
        return []
    digits = address[len(prefix):].split("?", 1)[0]
    return [int(digits)] if digits.isascii() and digits.isdigit() else []


# --- several items -------------------------------------------------------------

def _items(form):
    try:
        return browse.parse_items(form.get("item", []))
    except ValueError:
        return None


def batch(req):
    """Move or delete the ticked items (see the module comment)."""
    form = req.form()
    items = _items(form)
    action = common.first(form, "action")
    if items is None or action not in ("move", "delete"):
        return common.return_to(form, "/hub/files", refused="form")
    if not items:
        return common.return_to(form, "/hub/files", refused="choose")
    if action == "delete":
        common.check_password(req, form)
        return _delete_all(req, form, items)
    try:
        target = common.parse_id(common.first(form, "to"))
    except ValueError:
        return common.return_to(form, "/hub/files", refused="place")
    now_text = common.now_text(req.app)
    try:
        with req.app.db.write() as tx:
            for kind, item_id in items:
                if kind == "doc":
                    documents.move_tx(tx, item_id, target, now_text)
                else:
                    folders.move_tx(tx, item_id, target)
    except documents.NotFound:
        return common.return_to(form, "/hub/files", refused="gonefile")
    except folders.Invalid as invalid:
        return common.return_to(form, "/hub/files",
                                refused=invalid.key or "form")
    return common.return_to(form, common.folder_url(target),
                            drop=("select",), done="moved")


def _delete_all(req, form, items):
    app = req.app
    pairs = set()
    gone_folders = set()
    try:
        with app.db.write() as tx:
            for kind, item_id in items:
                if kind == "doc":
                    if tx.execute("SELECT 1 FROM documents WHERE id = ?",
                                  (item_id,)).fetchone() is not None:
                        documents.delete_tx(tx, app.data_dir, item_id)
                elif item_id not in gone_folders and tx.execute(
                        "SELECT 1 FROM folders WHERE id = ?",
                        (item_id,)).fetchone() is not None:
                    gone_folders |= set(folders._subtree_tx(tx, item_id))
                    pairs |= folders.delete_tx(tx, app.data_dir, item_id,
                                               recursive=True)
    except folders.Invalid as invalid:
        return common.return_to(form, "/hub/files",
                                refused=invalid.key or "form")
    app.db.checkpoint()
    shown = _folders_in(common.first(form, "back"))
    if shown and shown[0] in gone_folders:
        form = {}
    return common.return_to(form, "/hub/files", drop=("select",),
                            done="deleted")


# --- the order ---------------------------------------------------------------------

def _siblings_tx(tx, kind, into):
    if kind == "doc":
        rows = tx.execute("SELECT id FROM documents WHERE ifnull(folder, 0) "
                          "= ifnull(?, 0) ORDER BY position, id",
                          (into,)).fetchall()
        return [r["id"] for r in rows]
    rows = tx.execute("SELECT id, name FROM folders WHERE ifnull(parent, 0) "
                      "= ifnull(?, 0) ORDER BY position, id",
                      (into,)).fetchall()
    return [r["id"] for r in rows]


_RENUMBER = {"doc": "UPDATE documents SET position = ? WHERE id = ?",
             "folder": "UPDATE folders SET position = ? WHERE id = ?"}


def reorder(app, kind, item_id, into, before):
    """The item into folder `into` before sibling `before` (None: the
    end); the siblings renumbered. Returns the new order of ids. Raises
    documents.NotFound or folders.Invalid."""
    with app.db.write() as tx:
        if kind == "doc":
            documents.move_tx(tx, item_id, into, common.now_text(app))
        else:
            folders.move_tx(tx, item_id, into)
        siblings = [s for s in _siblings_tx(tx, kind, into) if s != item_id]
        if before is None:
            order = siblings + [item_id]
        elif before in siblings:
            at = siblings.index(before)
            order = siblings[:at] + [item_id] + siblings[at:]
        else:
            raise folders.Invalid(common.REFUSED["place"], "place")
        for n, one in enumerate(order, 1):
            tx.execute(_RENUMBER[kind], (n * 10, one))
    return order


def order_post(req):
    form = req.form()
    kind = common.first(form, "kind")
    try:
        item_id = common.parse_id(common.first(form, "id"))
        into = common.parse_id(common.first(form, "into"))
        before = common.parse_id(common.first(form, "before"))
        if kind not in ("doc", "folder") or item_id is None:
            raise ValueError(kind)
    except ValueError:
        return _order_answer(req, form, None, common.REFUSED["form"])
    try:
        order = reorder(req.app, kind, item_id, into, before)
    except documents.NotFound:
        return _order_answer(req, form, None, common.REFUSED["gonefile"],
                             404)
    except folders.Invalid as invalid:
        return _order_answer(req, form, None, invalid.sentence)
    return _order_answer(req, form, order, None, into=into)


def _order_answer(req, form, order, sentence, status=400, into=None):
    if req.wants_json():
        if order is None:
            return web.as_json({"ok": False, "sentence": sentence}, status)
        return web.as_json({"ok": True, "order": order})
    if order is None:
        return common.return_to(form, "/hub/files",
                                refused=common.refusal_key(sentence))
    return common.return_to(form, common.folder_url(into), done="ordered")


def routes():
    Route = routing.Route
    return [
        Route("GET", r"/hub/files", root_page, "cookie"),
        Route("GET", FOLDER, folder_page, "cookie"),
        Route("GET", r"/hub/files/move", move_page, "cookie"),
        Route("POST", r"/hub/files/folders", folder_create, "cookie"),
        Route("POST", FOLDER + "/rename", folder_rename, "cookie"),
        Route("POST", FOLDER + "/delete", folder_delete, "cookie"),
        Route("POST", r"/hub/files/order", order_post, "cookie"),
        Route("POST", r"/hub/files/batch", batch, "cookie",
              fields=1000),
    ]
