# rooms/hub2/app/files/rows.py — one row of the file browser's list (a
# folder or a file) and its menu.
#
# A row shows a type chip, the name (the link that opens it), the size and
# the day it changed. Its menu is a details element, so it opens without
# a script and on a phone: Open, Download, Versions, Rename (a small
# form), Move (the move page), Delete (with the hub password; an empty
# folder needs none), and in "Your order" Move up and Move down (the way
# without drag). In select mode a row carries a checkbox of the bulk form
# instead of a menu (forms cannot nest). Each row has data-kind and data-id
# for the drag script. Every value passes pages.render's escaping.

from core import pages
from files import common, filetypes, folders

render, join, Safe, url = pages.render, pages.join, pages.Safe, pages.url

_ROW = """<li class="row {kind}" id="{anchor}" data-kind="{kind}" \
data-id="{id}"{drag}>
{check}<span class="chip type-{group}">{chip}</span>
<span class="name"><a href="{href}">{name}</a>{place}</span>
<span class="meta">{meta}</span>
{menu}</li>
"""

_MENU = """<details class="row-menu"><summary aria-label="Actions for \
{name}"><span aria-hidden="true">⋯</span></summary>
<div class="menu-body">{items}</div></details>
"""

_RENAME = """<form class="rename" method="post" action="{action}">\
<input type="hidden" name="back" value="{back}">\
<label>New name <input name="{field}" value="{value}" maxlength="{max}" \
required></label><button type="submit">Rename</button></form>"""

_DELETE = """<form class="delete" method="post" action="{action}"{confirm}>\
<input type="hidden" name="back" value="{back}">{extra}\
<button type="submit" class="danger">Delete</button></form>"""

_PASSWORD = ('<label>Hub password <input name="password" type="password" '
             'required autocomplete="current-password"></label>')

_ORDER = """<form class="order" method="post" action="/hub/files/order">\
<input type="hidden" name="kind" value="{kind}">\
<input type="hidden" name="id" value="{id}">\
<input type="hidden" name="into" value="{into}">\
<input type="hidden" name="before" value="{before}">\
<input type="hidden" name="back" value="{back}">\
<button type="submit">{label}</button></form>"""


def anchor(kind, item_id):
    return "%s-%d" % ("folder" if kind == "folder" else "file", item_id)


def _link(href, label, css="button"):
    return render('<a class="{c}" href="{h}">{l}</a>', c=css, h=href, l=label)


def _move_link(code, back):
    return _link(url("files", "move", query={"item": code, "back": back}),
                 "Move")


def _order_forms(kind, item_id, into, neighbours, back):
    """Move up / Move down for "Your order": `neighbours` is the ids of
    the item's siblings of the same kind in order."""
    at = neighbours.index(item_id)
    parts = []
    if at > 0:
        parts.append(render(_ORDER, kind=kind, id=item_id, into=into,
                            before=neighbours[at - 1], back=back,
                            label="Move up"))
    if at < len(neighbours) - 1:
        before = neighbours[at + 2] if at + 2 < len(neighbours) else ""
        parts.append(render(_ORDER, kind=kind, id=item_id, into=into,
                            before=before, back=back, label="Move down"))
    return parts


def doc_menu(doc, back, order=None):
    """The menu of a file row; `order` is (into, sibling ids) in "Your
    order"."""
    items = [_link(common.open_href(doc, back),
                   "Open" if common.opens_inline(doc) else "Download"),
             _link(common.file_url(doc["id"], download=True), "Download"),
             _link(common.document_url(doc["id"]) + "#history",
                   "Versions (%d)" % doc["versions"]),
             render(_RENAME, action=url("documents", doc["id"], "rename"),
                    back=back, field="title", value=doc["title"], max=200),
             _move_link("d%d" % doc["id"], back)]
    if order is not None:
        items += _order_forms("doc", doc["id"], order[0], order[1], back)
    items.append(render(_DELETE, action=url("documents", doc["id"], "delete"),
                        back=back, extra=Safe(_PASSWORD), confirm=Safe("")))
    return render(_MENU, name=doc["title"], items=join(items))


def folder_menu(folder, back, held, order=None):
    """The menu of a folder row; `held` is (files, folders) directly
    inside it: a folder that holds something needs the password."""
    items = [_link(common.folder_url(folder["id"]), "Open"),
             render(_RENAME, action=url("files", "folder", folder["id"],
                                        "rename"),
                    back=back, field="name", value=folder["name"],
                    max=folders.NAME_MAX),
             _move_link("f%d" % folder["id"], back)]
    if order is not None:
        items += _order_forms("folder", folder["id"], order[0], order[1],
                              back)
    if any(held):
        extra = join([Safe('<input type="hidden" name="recursive" '
                           'value="1">'),
                      render('<p class="hint">Deletes {w} inside it too.</p>',
                             w=_held_words(held)),
                      Safe(_PASSWORD)])
        confirm = Safe("")
    else:
        extra = Safe("")
        confirm = render(' data-confirm="{q}"', q="Delete the empty folder "
                         "“%s”?" % folder["name"])
    items.append(render(_DELETE, action=url("files", "folder", folder["id"],
                                            "delete"),
                        back=back, extra=extra, confirm=confirm))
    return render(_MENU, name=folder["name"], items=join(items))


def _held_words(held):
    files, inside = held
    words = []
    if files:
        words.append(pages.plural(files, "file", "files"))
    if inside:
        words.append(pages.plural(inside, "folder", "folders"))
    return " and ".join(words) + " and everything"


def _check(code, label):
    return render('<label class="pick"><input type="checkbox" name="item" '
                  'value="{v}" form="batch"><span class="visually-hidden">'
                  'Select {l}</span></label>', v=code, l=label)


def folder_row(folder, held, back, select=False, order=None, tz=None):
    files, inside = held
    meta = pages.plural(files + inside, "item", "items")
    return render(
        _ROW, kind="folder", anchor=anchor("folder", folder["id"]),
        id=folder["id"], drag=Safe(' draggable="true"'),
        check=_check("f%d" % folder["id"], folder["name"]) if select
        else Safe(""), group="folder", chip="Folder",
        href=common.folder_url(folder["id"]), name=folder["name"],
        place=Safe(""), meta=meta,
        menu=Safe("") if select else folder_menu(folder, back, held, order))


def doc_row(doc, back, tz, sizes=True, select=False, order=None, place=None):
    """A file's row; `place` (the folder's path text) is shown in search
    results."""
    meta = [common.day_text(doc["saved"], tz)]
    if sizes:
        meta.insert(0, common.size_text(doc["size"]))
    place_html = Safe("")
    if place is not None:
        place_html = render('<a class="place" href="{h}">{p}</a>',
                            h=common.folder_url(doc["folder"]),
                            p=place or "Files (top)")
    return render(
        _ROW, kind="doc", anchor=anchor("doc", doc["id"]), id=doc["id"],
        drag=Safe(' draggable="true"'),
        check=_check("d%d" % doc["id"], doc["title"]) if select
        else Safe(""), group=filetypes.group(doc["ext"]),
        chip=filetypes.label(doc["ext"]), href=common.open_href(doc, back),
        name=doc["title"], place=place_html, meta=" · ".join(meta),
        menu=Safe("") if select else doc_menu(doc, back, order))
