# rooms/hub2/app/files/browse.py — the file browser's pages: /hub/files
# (the root) and /hub/files/folder/<id>, the search over the whole tree,
# and the move page.
#
# A folder's page: breadcrumbs, the tools (Add files with a file and a
# folder picker, New folder, New text file, Select), the search with its
# type filter, the sort, then the folders and the files (rows.py). The
# list is the drop zone for files dragged from the desktop (upload.js) and
# the place of the drag that reorders and moves (files.js); all of it has
# a form or a menu as the way without drag or a script. `?select=1` is
# the select mode: checkboxes and the bulk bar (Move to, Delete with the
# password once). `?q=` and/or `?type=` search every folder. Sorting:
# name (natural, without case), changed (newest first), size (largest
# first) or "Your order" (the user's drag order); folders always come
# first. The move page (`/hub/files/move?item=d5&item=f3`) chooses the
# place for one or more items and posts to the bulk route.

from core import backlink, pages, web
from files import common, documents, filetypes, folders, rows, storedfiles
from files import textedit

render, join, Safe, url = pages.render, pages.join, pages.Safe, pages.url

SEARCH_MAX = 200

_CRUMBS = '<nav class="crumbs" aria-label="Folders">{links}</nav>\n'

_UPLOAD = """<details class="tool add-files"{open}><summary>Add files\
</summary>
<form class="upload card" method="post" action="/hub/files/upload" \
enctype="multipart/form-data" data-upload data-folder="{folder}" \
data-limit="{limit}">
<input type="hidden" name="folder" value="{folder}">
<input type="hidden" name="back" value="{back}">
<label>Files <input name="file" type="file" multiple data-files-input>\
</label>
<label class="folder-pick" hidden>A whole folder <input type="file" \
multiple webkitdirectory data-folder-input></label>
<button type="submit" class="primary">Upload</button>
<p class="hint">Up to {mb} MB each: PDF, JPEG and PNG images, Word, Excel,
PowerPoint and OpenDocument files, text files and zips. You can also drop
files onto the list.</p>
<ul class="upload-list" aria-live="polite" data-upload-list></ul>
</form></details>
"""

_NEW_FOLDER = """<details class="tool"><summary>New folder</summary>
<form class="new-folder card" method="post" action="/hub/files/folders">
<input type="hidden" name="parent" value="{folder}">
<input type="hidden" name="back" value="{back}">
<label>Name <input name="name" maxlength="80" required \
autocomplete="off"></label>
<button type="submit" class="primary">Make the folder</button>
</form></details>
"""

_SEARCH = """<form class="search" method="get" action="/hub/files" \
role="search">
<label class="grow">Search all files <input type="search" name="q" \
value="{q}" maxlength="200"></label>
<label>Type <select name="type">{types}</select></label>
<button type="submit">Search</button>
</form>
"""

_BATCH = """<form id="batch" class="batch card" method="post" \
action="/hub/files/batch">
<input type="hidden" name="back" value="{back}">
<p class="hint" data-picked>Tick files and folders, then move or delete
them.</p>
<div class="pair"><label>Move to <select name="to">{options}</select>\
</label><button type="submit" name="action" value="move">Move</button></div>
<div class="pair"><label>Hub password <input name="password" \
type="password" autocomplete="current-password"></label>\
<button type="submit" name="action" value="delete" class="danger">\
Delete</button></div>
<p class="actions"><button type="button" data-select-all hidden>Select all\
</button><a class="button" href="{done}">Done</a></p>
</form>
"""


def _crumbs(chain, current_label=None):
    links = [render('<a href="/hub/files" data-drop-folder="">Files</a>')]
    for row in chain:
        links.append(render('<a href="{h}" data-drop-folder="{i}">{n}</a>',
                            h=common.folder_url(row["id"]), i=row["id"],
                            n=row["name"]))
    if current_label:
        links.append(render('<span>{t}</span>', t=current_label))
    if len(links) > 1 and not current_label:
        last = chain[-1]
        links[-1] = render('<a href="{h}" aria-current="page">{n}</a>',
                           h=common.folder_url(last["id"]), n=last["name"])
    return render(_CRUMBS, links=join(links))


def _type_options(chosen):
    parts = [common.option("", "Any type", chosen)]
    parts += [common.option(key, word, chosen)
              for key, word in filetypes.GROUP_WORDS.items()]
    return join(parts)


def _sort_links(folder_id, chosen, extra):
    links = []
    for key in common.SORTS:
        query = dict(extra, sort=key)
        address = common.folder_url(folder_id, query=query)
        if key == chosen:
            links.append(render('<a href="{h}" aria-current="true">{w}</a>',
                                h=address, w=common.SORT_WORDS[key]))
        else:
            links.append(render('<a href="{h}">{w}</a>', h=address,
                                w=common.SORT_WORDS[key]))
    return render('<p class="sort">Sort: {l}</p>', l=join(links))


def sort_folders(found, sort):
    if sort == "own":
        return found
    if sort == "date":
        return sorted(found, key=lambda f: f["created"], reverse=True)
    return sorted(found, key=lambda f: (folders.natural_key(f["name"]),
                                        f["id"]))


def sort_docs(found, sort):
    if sort == "own":
        return found
    if sort == "date":
        return sorted(found, key=lambda d: (d["saved"], d["id"]),
                      reverse=True)
    if sort == "size":
        return sorted(found, key=lambda d: (-d["size"],
                                            folders.natural_key(d["title"])))
    return sorted(found, key=lambda d: (folders.natural_key(d["title"]),
                                        d["ext"], d["id"]))


def _list(req, folder_id, sort, select, back):
    db = req.app.db
    sizes = common.setting(req.app, "sizes") == "on"
    subs = sort_folders(folders.children(db, folder_id), sort)
    docs = sort_docs(documents.in_folder(db, folder_id), sort)
    into = "" if folder_id is None else folder_id
    folder_ids = [f["id"] for f in subs]
    doc_ids = [d["id"] for d in docs]
    parts = []
    for folder in subs:
        order = (into, folder_ids) if sort == "own" else None
        parts.append(rows.folder_row(folder, folders.holds(db, folder["id"]),
                                     back, select=select, order=order))
    for doc in docs:
        order = (into, doc_ids) if sort == "own" else None
        parts.append(rows.doc_row(doc, back, req.app.tz, sizes=sizes,
                                  select=select, order=order))
    if not parts:
        parts.append(render('<li class="empty">This folder is empty. Add '
                            'files, or drop them here.</li>'))
    return render('<ul class="file-list" data-dropzone data-folder="{f}" '
                  'data-order="{o}">{rows}</ul>', f=into, o=sort,
                  rows=join(parts))


def _search_words(req):
    return " ".join(req.arg("q").split())[:SEARCH_MAX]


def _results(req, query, kind, sort, select, back):
    """Every file whose title (and folder path) holds all words of the
    query, of type `kind` when given; the folders whose name matches."""
    db = req.app.db
    words = storedfiles.fold(query).split()
    places = dict(folders.all_paths(db))
    sizes = common.setting(req.app, "sizes") == "on"
    found_folders = []
    if words and not kind:
        found_folders = [f for f in db.dicts("SELECT * FROM folders")
                         if all(w in storedfiles.fold(f["name"])
                                for w in words)]
    docs = []
    for doc in documents.every(db):
        if kind and filetypes.group(doc["ext"]) != kind:
            continue
        haystack = storedfiles.fold(doc["title"] + "." + doc["ext"])
        if all(w in haystack for w in words):
            docs.append(doc)
    parts = [rows.folder_row(f, folders.holds(db, f["id"]), back,
                             select=select)
             for f in sort_folders(found_folders, "name")]
    parts += [rows.doc_row(d, back, req.app.tz, sizes=sizes, select=select,
                           place=places.get(d["folder"], ""))
              for d in sort_docs(docs, "name" if sort == "own" else sort)]
    count = len(docs) + len(found_folders)
    head = pages.paragraph("%s found." % pages.plural(count, "match",
                                                     "matches"))
    if not parts:
        parts.append(render('<li class="empty">Nothing matches.</li>'))
    return join([head, render('<ul class="file-list results">{r}</ul>',
                              r=join(parts))])


def page(req, folder_id):
    """The browser at a folder (None: the root); 404 for a gone one."""
    db = req.app.db
    chain = folders.chain(db, folder_id) if folder_id is not None else []
    if folder_id is not None and not chain:
        raise web.HttpError(404)
    query = _search_words(req)
    kind = req.arg("type") if req.arg("type") in filetypes.GROUP_WORDS \
        else ""
    sort = common.sort_of(req)
    select = req.arg("select") == "1"
    default = common.folder_url(folder_id)
    back = common.here(default)
    into = "" if folder_id is None else folder_id
    searching = bool(query or kind)
    parts = [common.messages(req),
             Safe('<p id="files-said" class="notice" role="status"></p>'),
             _crumbs(chain, "Search" if searching else None)]
    limit = common.upload_limit(req.app)
    tools = [render(_UPLOAD, folder=into, back=back, limit=limit,
                    mb=limit // 1000000,
                    open=Safe(" open") if not searching and not select and
                    not documents.in_folder(db, folder_id) and
                    not folders.children(db, folder_id) else Safe("")),
             render(_NEW_FOLDER, folder=into, back=back),
             render('<a class="button tool" href="{h}">New text file</a>',
                    h=textedit.new_url(folder_id))]
    keep = {k: v for k, v in (("q", query), ("type", kind)) if v}
    if req.arg("sort") in common.SORTS:
        keep["sort"] = req.arg("sort")
    if select:
        done = common.folder_url(folder_id, query=keep or None)
    else:
        tools.append(render('<a class="button tool" href="{h}">Select</a>',
                            h=common.folder_url(folder_id, query=dict(
                                keep, select=1))))
    parts.append(render('<div class="tools">{t}</div>', t=join(tools)))
    parts.append(render(_SEARCH, q=query, types=_type_options(kind)))
    if select:
        parts.append(render(_BATCH, back=back, done=done,
                            options=common.folder_options(db)))
    sort_extra = {k: v for k, v in keep.items() if k != "sort"}
    parts.append(_sort_links(folder_id, sort, sort_extra))
    if searching:
        parts.append(_results(req, query, kind, sort, select, back))
    else:
        parts.append(_list(req, folder_id, sort, select, back))
    title = chain[-1]["name"] if chain else "Files"
    lead = folders.SEPARATOR.join(r["name"] for r in chain[:-1]) \
        if len(chain) > 1 else ""
    return pages.layout(title, join(parts), current="files", lead=lead)


# --- the move page ---------------------------------------------------------------

def parse_items(values):
    """[("doc"|"folder", id)] from values "d5" / "f3"; ValueError for a
    malformed one."""
    found = []
    for value in values:
        value = value.strip()
        if len(value) < 2 or value[0] not in "df" or \
                not value[1:].isascii() or not value[1:].isdigit() or \
                len(value) > 13:
            raise ValueError("item")
        item = ("doc" if value[0] == "d" else "folder", int(value[1:]))
        if item not in found:
            found.append(item)
    return found


def move_page(req):
    """GET /hub/files/move?item=d5&item=f3[&back=...]: where to."""
    db = req.app.db
    try:
        items = parse_items(req.query.get("item", []))
    except ValueError:
        raise web.HttpError(404) from None
    if not items:
        raise web.HttpError(404)
    names, leave = [], set()
    for kind, item_id in items:
        if kind == "doc":
            doc = documents.get(db, item_id)
            if doc is None:
                raise web.HttpError(404)
            names.append(doc["title"])
        else:
            folder = folders.get(db, item_id)
            if folder is None:
                raise web.HttpError(404)
            names.append(folder["name"])
            leave |= set(folders.subtree_ids(db, item_id))
    back = backlink.safe_back(req.arg("back"), "/hub/files")
    options = [common.option("", "Files (top)", "")]
    options += [common.option(fid, text, "")
                for fid, text in folders.all_paths(db) if fid not in leave]
    hidden = join(render('<input type="hidden" name="item" value="{v}">',
                         v=("d" if k == "doc" else "f") + str(i))
                  for k, i in items)
    form = render(
        '<form class="move card" method="post" action="/hub/files/batch">'
        '<input type="hidden" name="action" value="move">{hidden}'
        '<input type="hidden" name="back" value="{back}">'
        '<label>Move to <select name="to">{options}</select></label>'
        '<p class="actions"><button type="submit" class="primary">Move'
        '</button><a class="button" href="{back}">Cancel</a></p></form>',
        hidden=hidden, back=back, options=join(options))
    lead = pages.and_list(names) if len(names) <= 3 else \
        pages.plural(len(names), "item", "items")
    return web.html(pages.layout("Move", form, current="files", lead=lead))
