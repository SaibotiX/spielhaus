# rooms/hub2/app/files/__init__.py — the files feature: one file browser
# over a folder tree, stored documents with versions, the text editor and
# the unpacking of zips. Other features call files.documents and
# files.folders (the PDF viewer, the dump import); this package imports no
# other feature except the two lazy calls named in common.viewer_url and
# uploads.version_upload.
#
# Its settings (the fold "Files" on /hub/settings): the default sort, the
# sizes in the list, what an upload does when a file of that name is in
# the folder already, and the largest upload. Its tick job runs the
# documents sweep once a day (the UTC date of the last run is kept in meta
# "files.sweep").

from core import db as dbmod
from core import feature, settings
from files import api, docroutes, folderroutes, schema, storedfiles
from files import textedit, uploads

SWEEP_KEY = "files.sweep"

SETTINGS = [
    settings.Definition(
        "sort", "choice", "name", "Sort files by",
        hint="A list's own Sort links change it for that visit.",
        choices=("name", "date", "size", "own"),
        choice_labels={"name": "name", "date": "the day they changed",
                       "size": "size", "own": "your own order"}),
    settings.Definition("sizes", "switch", "on", "Show file sizes in lists"),
    settings.Definition(
        "collision", "choice", "ask",
        "When a file of that name is in the folder already",
        choices=("ask", "version", "both"),
        choice_labels={"ask": "ask each time",
                       "version": "store it as a new version",
                       "both": "keep both"}),
    settings.Definition("upload_mb", "int", "64", "Largest upload in MB",
                        hint="At most 64.", min=1, max=64),
]


def _routes():
    return (uploads.routes() + textedit.routes() + docroutes.routes() +
            folderroutes.routes() + api.routes())


def _start(app):
    def sweep_daily(budget):
        today = dbmod.utc_now_text(app.wall_clock())[:10]
        if app.db.meta_get(SWEEP_KEY, "") == today or not budget.spend(1):
            return
        counts = storedfiles.sweep(app.db, app.data_dir)
        app.db.meta_set(SWEEP_KEY, today)
        if counts["removed"] or counts["missing"]:
            print("hub2: documents sweep: %d unnamed removed, %d versions "
                  "without a file" % (counts["removed"], counts["missing"]),
                  flush=True)

    app.scheduler.register("files-sweep", sweep_daily)


def _export(db):
    return {
        "folders": db.dicts("SELECT * FROM folders ORDER BY id"),
        "documents": db.dicts("SELECT * FROM documents ORDER BY id"),
        "document_versions": db.dicts("SELECT * FROM document_versions "
                                      "ORDER BY document, number"),
    }


FEATURE = feature.Feature(
    name="files",
    title="Files",
    menu=("Files", "/hub/files"),
    migrations=schema.MIGRATIONS,
    routes=_routes,
    settings=SETTINGS,
    styles=["files/files.css"],
    scripts=["files/upload.js", "files/files.js"],
    start=_start,
    export=_export,
)
