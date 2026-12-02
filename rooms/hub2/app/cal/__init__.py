# rooms/hub2/app/cal/__init__.py — the Week calendar: the hub's own tables
# are its only truth (schema.py). Entries come in by the Week's forms, by
# a CSV or iCalendar file on the import page, by the API and by the dump
# import (entries.create, importer.parse_ics / parse_csv); they repeat by
# rule (rules.py, expanded at read time by occur.py) and leave as
# iCalendar files (export.py). The page is weekpage.py with the grid of
# weekgrid.py and weekhtml.py, the forms of weekentry.py and weekforms.py,
# the routes of weektab.py, calpages.py (the calendars), calio.py (import,
# export, search) and api.py (scripts).

from core import feature, routing, web

from cal import api, calio, calpages, importer, prefs, schema, weektab

ENTRY = r"/hub/week/entries/(?P<uid>[^/]{1,400})"
CALENDAR = r"/hub/week/calendars/(?P<slug>[a-z0-9-]{1,40})"


def routes():
    """The calendar's rows, in match order."""
    Route = routing.Route
    json_t = (web.JSON_TYPE,)
    multipart_t = (calio.MULTIPART,)
    return [
        Route("GET", r"/hub/week", weektab.week, "cookie"),
        Route("GET", r"/hub/week/new", weektab.new_form, "cookie"),
        Route("POST", r"/hub/week/entries", weektab.create, "cookie"),
        Route("GET", ENTRY, weektab.entry_page, "cookie"),
        Route("POST", ENTRY + "/edit", weektab.edit, "cookie"),
        Route("POST", ENTRY + "/delete", weektab.delete, "cookie"),
        Route("POST", ENTRY + "/move", weektab.move, "cookie"),
        Route("GET", r"/hub/week/search", calio.search, "cookie"),
        Route("GET", r"/hub/week/import", calio.import_page, "cookie"),
        Route("POST", r"/hub/week/import", calio.import_post, "cookie",
              cap=calio.CAP_IMPORT, types=multipart_t,
              refusal="Send the file with the import page's form."),
        Route("GET", r"/hub/week/export\.ics", calio.export_all, "cookie"),
        Route("GET", r"/hub/week/calendars", calpages.listing, "cookie"),
        Route("POST", r"/hub/week/calendars", calpages.create, "cookie"),
        Route("GET", CALENDAR + r"/export\.ics", calio.export_one, "cookie"),
        Route("POST", CALENDAR + "/edit", calpages.edit, "cookie"),
        Route("POST", CALENDAR + "/hide", calpages.hide, "cookie"),
        Route("POST", CALENDAR + "/show", calpages.show, "cookie"),
        Route("POST", CALENDAR + "/up", calpages.up, "cookie"),
        Route("POST", CALENDAR + "/down", calpages.down, "cookie"),
        Route("POST", CALENDAR + "/delete", calpages.delete,
              "cookie+password"),
        Route("GET", r"/hub/cal/calendars\.css", calpages.css, "none"),
        Route("GET", r"/hub/api/cal/entries", api.list_entries, "key",
              fmt="json"),
        Route("POST", r"/hub/api/cal/entries", api.create_entry, "key",
              fmt="json", types=json_t),
        Route("DELETE", r"/hub/api/cal/entries/(?P<uid>[^/]{1,400})",
              api.delete_entry, "key", fmt="json"),
        Route("POST", r"/hub/api/cal/import", api.import_file, "key",
              fmt="json", cap=calio.CAP_IMPORT, types=api.IMPORT_TYPES),
    ]


def start(app):
    """Seed the first calendars once; remember the hub's zone for
    importer.parse_ics outside a request."""
    schema.seed(app)
    importer.STARTED["tz"] = app.tz


FEATURE = feature.Feature(
    name="cal",
    title="Calendar",
    migrations=schema.MIGRATIONS,
    routes=routes,
    settings=prefs.DEFINITIONS,
    menu=("Week", "/hub/week"),
    styles=["cal/grid.css", "cal/week.css"],
    scripts=["cal/week.js"],
    start=start,
    export=schema.export,
    settings_links=[("Calendars: order, colours, show and hide",
                     "/hub/week/calendars"),
                    ("Import entries (CSV or iCalendar)", "/hub/week/import"),
                    ("Export everything (.ics)", "/hub/week/export.ics")],
)
