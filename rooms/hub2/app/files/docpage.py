# rooms/hub2/app/files/docpage.py — one file's page: its title, type,
# size and folder, Open and Download, the note, "Rename or add a note",
# "Move to", "Upload a new version" (it sends the version it was opened
# on as `base`, so a version saved in between is reported, not lost),
# "Unpack here" for a zip, the history with "Make current" and "Delete this
# version", and "Delete this file". The deletes carry the hub password.
# Rendering only; docroutes.py answers the routes.

from core import pages
from files import common, documents, filetypes, folders

render, join, Safe, url = pages.render, pages.join, pages.Safe, pages.url

ORIGIN_WORDS = {"upload": "uploaded", "viewer": "saved in the viewer",
                "restore": "made current again", "pages": "pages inserted",
                "text": "written in the hub", "unpack": "unpacked from a zip",
                "dump": "imported"}
OFFICE_HINT = ("This file opens as a download: the viewer shows PDFs. To "
               "read it in the viewer, save it as a PDF on your computer "
               "and upload the PDF beside it.")

_EDIT = """<form class="document-edit" method="post" action="{action}">
<label>Title <input name="title" value="{title}" maxlength="200" required>\
</label>
<label>Note <textarea name="note" maxlength="1000" rows="3">{note}\
</textarea></label>
<button type="submit" class="primary">Save</button>
</form>
"""

_MOVE = """<form class="document-move" method="post" action="{action}">
<label>Move to <select name="to">{options}</select></label>
<button type="submit">Move</button>
</form>
"""

_VERSION_UPLOAD = """<form class="upload card" method="post" action="{action}"
 data-upload data-version="{base}">
<input type="hidden" name="base" value="{base}">
<label>File <input name="file" type="file" required data-files-input>\
</label>
<button type="submit" class="primary">Upload the new version</button>
<noscript><p class="error">Uploading a new version needs JavaScript.</p>\
</noscript>
<ul class="upload-list" aria-live="polite" data-upload-list></ul>
<p class="hint">The current file stays in the history below.</p>
</form>
"""

_UNPACK = """<form class="unpack card" method="post" action="{action}">
<p>Each file of the zip the hub can keep becomes a file beside it, in a
folder named after its folder in the zip. Unpacking again adds a new
version only where a file changed.</p>
<button type="submit" class="primary">Unpack here</button></form>
"""

_DELETE = """<form class="document-delete" method="post" action="{action}">
<p>Deleting removes the file and its {n} from the hub at once.</p>
<label>Hub password <input name="password" type="password" required
 autocomplete="current-password"></label>
<button type="submit" class="danger">Delete {title}</button>
</form>
"""

_VERSION_ROW = """<tr><td>{number}</td><td>{saved}</td><td>{size}</td>\
<td>{origin}</td><td class="actions">{actions}</td></tr>
"""


def _origin(version):
    if version["origin"] == "restore" and version["restored_from"]:
        return "version %d made current" % version["restored_from"]
    if version.get("description"):
        return version["description"]
    return ORIGIN_WORDS.get(version["origin"], version["origin"])


def _version_actions(doc, version, only):
    number = version["number"]
    word = "Open" if filetypes.is_inline(version["ext"], version["ctype"]) \
        else "Download"
    parts = [render('<a class="button" href="{h}">{w}</a>',
                    h=common.file_url(doc["id"], number), w=word)]
    if number != doc["version"]:
        parts.append(render(
            '<form class="version-restore" method="post" action="{a}">'
            '<button type="submit">Make current</button></form>',
            a=url("documents", doc["id"], "versions", number, "restore")))
    if not only:
        parts.append(pages.edit_block("Delete", render(
            '<form class="version-delete" method="post" action="{a}">'
            '<label>Hub password <input name="password" type="password" '
            'required autocomplete="current-password"></label>'
            '<button type="submit" class="danger">Delete version {n}'
            '</button></form>',
            a=url("documents", doc["id"], "versions", number, "delete"),
            n=number)))
    return join(parts)


def history(doc, versions, tz):
    rows = []
    only = len(versions) == 1
    for version in versions:
        number = "%d (current)" % version["number"] \
            if version["number"] == doc["version"] \
            else str(version["number"])
        rows.append(render(
            _VERSION_ROW, number=number,
            saved=common.day_text(version["created"], tz, with_time=True),
            size="%s · %s" % (common.size_text(version["size"]),
                                   filetypes.label(version["ext"])),
            origin=_origin(version),
            actions=_version_actions(doc, version, only)))
    return render(
        '<h2 id="history">History</h2><p class="hint">The hub keeps the '
        'original and the nine newest versions; an older one goes when an '
        'eleventh is saved.</p><div class="table-wrap"><table '
        'class="versions"><thead><tr><th scope="col">Version</th>'
        '<th scope="col">Saved</th><th scope="col">Size</th>'
        '<th scope="col">How</th><th scope="col">Actions</th></tr></thead>'
        '<tbody>{r}</tbody></table></div>', r=join(rows))


def page(app, doc, message=Safe(""), error="", typed=None):
    """The file's page. `typed` holds the edit form's refused values (it
    opens again with them)."""
    db = app.db
    typed = typed or {}
    versions = documents.versions(db, doc["id"])
    place = folders.path_text(db, doc["folder"]) or "Files (top)"
    here = common.document_url(doc["id"])
    parts = [message]
    if error:
        parts.append(pages.error_line(error))
    links = [render('<a class="button primary" href="{h}">{w}</a>',
                    h=common.open_href(doc, here),
                    w="Open" if common.opens_inline(doc) else "Download"),
             render('<a class="button" href="{h}">Download</a>',
                    h=common.file_url(doc["id"], download=True)),
             render('<a class="button" href="{h}">Back to {p}</a>',
                    h=common.folder_url(doc["folder"]) + "#file-%d" %
                    doc["id"], p=place)]
    parts.append(render('<p class="actions">{l}</p>', l=join(links)))
    if doc["ext"] in filetypes.OFFICE and doc["ext"] != "zip":
        parts.append(render('<p class="hint">{t}</p>', t=OFFICE_HINT))
    if doc["note"]:
        parts.append(render('<p class="note">{n}</p>', n=doc["note"]))
    parts.append(pages.edit_block("Rename or add a note", render(
        _EDIT, action=url("documents", doc["id"], "edit"),
        title=typed.get("title", doc["title"]),
        note=typed.get("note", doc["note"])), open=bool(typed)))
    parts.append(pages.edit_block("Move to another folder", render(
        _MOVE, action=url("documents", doc["id"], "move"),
        options=common.folder_options(db, doc["folder"] or ""))))
    if doc["ext"] == "zip":
        parts.append(render(_UNPACK,
                            action=url("documents", doc["id"], "unpack")))
    parts.append(render('<h2>Upload a new version</h2>'))
    parts.append(render(_VERSION_UPLOAD,
                        action=url("documents", doc["id"], "versions"),
                        base=doc["version"]))
    parts.append(history(doc, versions, app.tz))
    parts.append(pages.edit_block("Delete this file", render(
        _DELETE, action=url("documents", doc["id"], "delete"),
        n=pages.plural(len(versions), "version", "versions"),
        title=doc["title"])))
    lead = " · ".join([filetypes.label(doc["ext"]),
                            common.size_text(doc["size"]), place])
    return pages.layout(doc["title"], join(parts), current="files",
                        lead=lead)
