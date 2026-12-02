# rooms/hub2/app/dump/listpage.py — the Import page (/hub/import): start a
# new import (files, a whole folder where the browser has a folder picker,
# a zip; files dropped onto the box go too) and the list of imports with
# their state, each with Discard (live ones) or Remove from the list
# (done or discarded ones). The files are sent by www/dump/upload.js, one
# request per file; without a script the page says that sending needs
# it. Also the upload box the plan page reuses for "Add more files".

from core import db as dbmod
from core import pages
from dump import piles
from files import folders

_LEAD = ("Drop a pile of files here. Nothing goes into Files or the "
         "calendar until you have checked the plan and pressed Apply.")

_UPLOAD = """<form class="dump-upload" method="post" action="{action}" \
data-dump-upload data-dump="{dump}" data-limit="64000000">
<label for="dump-files{suffix}">Files</label>
<input id="dump-files{suffix}" type="file" multiple data-dump-files>
<p class="hint">Choose as many as you like. A zip is unpacked into its \
files.</p>
<p class="dump-folder-pick" hidden data-dump-folder-pick>\
<label for="dump-folder{suffix}">Or a whole folder</label>
<input id="dump-folder{suffix}" type="file" webkitdirectory multiple \
data-dump-folder></p>
{fields}<p class="hint dump-drop-hint" hidden data-dump-drop-hint>You can \
also drop files and folders onto this box.</p>
<button type="submit" class="primary">{button}</button>
<ul class="dump-progress" data-dump-list></ul>
<p class="hub-line" role="status" data-dump-words></p>
</form>
<noscript><p class="error">Sending files needs JavaScript in this \
browser.</p></noscript>
"""

_START_FIELDS = """<label for="dump-base">Into the folder</label>
<input id="dump-base" name="folder" type="text" list="dump-paths" \
value="{base}" maxlength="1000" autocomplete="off">
<p class="hint">Leave it empty for the top of Files. Folders that do not \
exist yet are made when you apply.</p>
<label class="check"><input type="checkbox" name="keep" value="on"\
{checked}> Keep the pile’s own folders inside it</label>
"""

_ITEM = """<li class="card dump-entry">
<p class="line"><a class="title" href="{href}">{name}</a> \
<span class="badge">{state}</span></p>
<p class="meta">{files} · started {day}</p>
{form}</li>
"""

_DISCARD = """<form method="post" action="{action}" data-confirm="Discard \
this import? The files sent to it are removed from the hub; nothing in \
Files or the calendar changes.">
<button type="submit" class="danger">Discard</button></form>
"""

_REMOVE = """<form method="post" action="{action}">
<button type="submit">Remove from the list</button></form>
"""


def datalist(db):
    """The datalist of every folder path (id "dump-paths")."""
    options = pages.join(pages.render('<option value="{v}"></option>',
                                      v=text)
                         for _id, text in folders.all_paths(db))
    return pages.render('<datalist id="dump-paths">{o}</datalist>\n',
                        o=options)


def upload_box(dump_id=None, base="", keep=True):
    """The upload form: for a new import (dump_id None: it posts to
    /hub/import, and the script sends the files to the new import) or for
    more files into an existing one."""
    if dump_id is None:
        fields = pages.render(_START_FIELDS, base=base,
                              checked=pages.Safe(" checked") if keep
                              else pages.Safe(""))
        return pages.render(_UPLOAD, action="/hub/import", dump="",
                            suffix="", fields=fields,
                            button="Start the import")
    return pages.render(_UPLOAD, action=pages.url("import", dump_id, "items"),
                        dump=dump_id, suffix="-more", fields=pages.Safe(""),
                        button="Send these files")


def local_day(app, utc_text):
    """A stored UTC time as the hub's local day ("Mon 20 May")."""
    try:
        moment = dbmod.parse_utc_text(utc_text)
    except (TypeError, ValueError):
        return ""
    return pages.day_label(moment.astimezone(app.tz).date())


def _entry(app, row):
    href = pages.url("import", row["id"])
    if row["state"] in piles.LIVE:
        form = pages.render(_DISCARD, action=pages.url("import", row["id"],
                                                       "discard"))
    else:
        form = pages.render(_REMOVE, action=pages.url("import", row["id"],
                                                      "remove"))
    files = pages.plural(row["items"], "file", "files")
    if row["state"] == "done" or row["applied"]:
        files += ", %d applied" % row["applied"]
    return pages.render(_ITEM, href=href, name=row["name"],
                        state=piles.STATE_WORDS.get(row["state"],
                                                    row["state"]),
                        files=files, day=local_day(app, row["created"]),
                        form=form)


def page(app, message="", error=""):
    rows = piles.listing(app.db)
    parts = []
    if message:
        parts.append(pages.notice(message))
    if error:
        parts.append(pages.error_line(error))
    parts.append(pages.render(
        '<section class="card dump-new" data-dump-dropzone>'
        '<h2>New import</h2>{box}</section>\n',
        box=upload_box(None, app.settings.value("dump", "folder"),
                       app.settings.value("dump", "keep") == "on")))
    parts.append(pages.render("<h2>Imports</h2>\n"))
    if rows:
        parts.append(pages.render('<ul class="dump-entries">{i}</ul>\n',
                                  i=pages.join(_entry(app, r) for r in rows)))
    else:
        parts.append(pages.paragraph("No imports yet."))
    parts.append(datalist(app.db))
    return pages.layout("Import", pages.join(parts), current="dump",
                        lead=_LEAD)
