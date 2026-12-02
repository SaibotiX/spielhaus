# rooms/hub2/app/dump/__init__.py — the dump import: the user drops a pile
# (many files, a whole folder or a zip); it lands in a staging area
# (data/dump/<id>/, staging.py), never directly in Files. The hub plans one
# row per file (plan.py: by rule, or by a script's proposal through the
# key API), the user reviews it (planpage.py, rowhtml.py) and
# Apply (applying.py) moves the files into Files (files.documents.store,
# files.folders.ensure) and the entries into the calendar
# (cal.importer.apply, cal.entries.create). The rows live in the database
# (piles.py, schema.py), so a plan survives a reload.
#
# Settings (the fold "Import"): the default base folder, the default
# calendar for found dates, and whether the pile's own folders are kept.
# Its tick job runs the staging sweep once a day (the UTC date of the last
# run is kept in meta "dump.sweep").

from core import db as dbmod
from core import feature, settings
from dump import routes, schema, staging

SWEEP_KEY = "dump.sweep"

SETTINGS = [
    settings.Definition(
        "folder", "text", "Inbox", "Default folder for imports",
        hint="Where an import's files go unless you choose another folder; "
        "folders inside it are written as A / B. Empty: the top of Files.",
        max=400),
    settings.Definition(
        "calendar", "text", "", "Calendar for found dates",
        hint="The short name of a calendar (see the calendars page). Empty: "
        "the calendar's own default.", max=40),
    settings.Definition(
        "keep", "switch", "on", "Keep a pile’s own folders",
        hint="A folder you send keeps its folders inside the import's "
        "folder."),
]


def _start(app):
    def sweep_daily(budget):
        today = dbmod.utc_now_text(app.wall_clock())[:10]
        if app.db.meta_get(SWEEP_KEY, "") == today or not budget.spend(1):
            return
        staging.sweep(app)
        app.db.meta_set(SWEEP_KEY, today)

    app.scheduler.register("dump-sweep", sweep_daily)


FEATURE = feature.Feature(
    name="dump",
    title="Import",
    menu=("Import", "/hub/import"),
    migrations=schema.MIGRATIONS,
    routes=routes.routes,
    settings=SETTINGS,
    styles=["dump/dump.css"],
    scripts=["dump/upload.js"],
    start=_start,
    export=schema.export,
)
