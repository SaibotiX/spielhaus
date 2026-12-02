# rooms/hub2/app/cal/schema.py — the calendar's tables, its first-start
# seed and its part of the export.
#
#   calendars         id, slug (unique, never changes), name, colour
#                     (#rgb or #rrggbb), position (the order on every
#                     page), hidden (1: its entries stay off the Week),
#                     created
#   events            one row per entry or series: uid (unique), the
#                     calendar's slug, title, place, notes, start and end
#                     as LOCAL wall time ("YYYY-MM-DDTHH:MM" for a timed
#                     entry, "YYYY-MM-DD" for a whole-day one whose end is
#                     its last day, inclusive), all_day, rule (JSON, see
#                     rules.py) and until (a local date) for a series,
#                     source (manual, csv, ics, api, dump),
#                     created and updated (UTC text)
#   event_exceptions  one occurrence of a series: event, day (the
#                     occurrence's original local date), kind skip or
#                     change, and for a change the new start, end, title,
#                     place, notes (NULL: as the series)
# Local wall time is stored, not UTC, because a series keeps its wall
# time across a DST change; the grid converts through core.timeutil where
# an instant is needed. A row of a deleted event takes its exceptions
# along (ON DELETE CASCADE).

from core import db as dbmod

SEED = (("personal", "Personal", "#2f5fb3"),
        ("work", "Work", "#2e7d32"),
        ("free-time", "Free time", "#c2410c"))
SEED_KEY = "cal:seeded"


def _step_1(tx):
    tx.execute("CREATE TABLE calendars ("
               " id INTEGER PRIMARY KEY,"
               " slug TEXT NOT NULL UNIQUE,"
               " name TEXT NOT NULL,"
               " colour TEXT NOT NULL,"
               " position INTEGER NOT NULL DEFAULT 0,"
               " hidden INTEGER NOT NULL DEFAULT 0,"
               " created TEXT NOT NULL)")
    tx.execute("CREATE TABLE events ("
               " id INTEGER PRIMARY KEY,"
               " uid TEXT NOT NULL UNIQUE,"
               " calendar TEXT NOT NULL REFERENCES calendars (slug)"
               "  ON DELETE CASCADE,"
               " title TEXT NOT NULL,"
               " place TEXT NOT NULL DEFAULT '',"
               " notes TEXT NOT NULL DEFAULT '',"
               " start TEXT NOT NULL,"
               " \"end\" TEXT NOT NULL,"
               " all_day INTEGER NOT NULL DEFAULT 0,"
               " rule TEXT,"
               " until TEXT,"
               " source TEXT NOT NULL DEFAULT 'manual',"
               " created TEXT NOT NULL,"
               " updated TEXT NOT NULL)")
    tx.execute("CREATE INDEX events_start ON events (start)")
    tx.execute("CREATE INDEX events_calendar ON events (calendar)")
    tx.execute("CREATE TABLE event_exceptions ("
               " event INTEGER NOT NULL REFERENCES events (id)"
               "  ON DELETE CASCADE,"
               " day TEXT NOT NULL,"
               " kind TEXT NOT NULL CHECK (kind IN ('skip', 'change')),"
               " start TEXT,"
               " \"end\" TEXT,"
               " title TEXT,"
               " place TEXT,"
               " notes TEXT,"
               " PRIMARY KEY (event, day))")


MIGRATIONS = [_step_1]


def seed(app):
    """First start: the three seeded calendars (never again, even when
    the user deleted them)."""
    db = app.db
    if db.meta_get(SEED_KEY):
        return False
    now = dbmod.utc_now_text(app.wall_clock())
    with db.write() as tx:
        for position, (slug, name, colour) in enumerate(SEED, 1):
            tx.execute("INSERT INTO calendars (slug, name, colour, position,"
                       " created) VALUES (?, ?, ?, ?, ?)"
                       " ON CONFLICT (slug) DO NOTHING",
                       (slug, name, colour, position, now))
        dbmod.meta_set_tx(tx, SEED_KEY, "1")
    return True


def export(db):
    """The calendar's tables for GET /hub/api/export.json."""
    return {
        "calendars": db.dicts("SELECT slug, name, colour, position, hidden,"
                              " created FROM calendars ORDER BY position,"
                              " slug"),
        "events": db.dicts("SELECT uid, calendar, title, place, notes,"
                           " start, \"end\", all_day, rule, until, source,"
                           " created, updated FROM events ORDER BY start,"
                           " uid"),
        "event_exceptions": db.dicts(
            "SELECT e.uid AS event, x.day, x.kind, x.start, x.\"end\","
            " x.title, x.place, x.notes FROM event_exceptions x JOIN events"
            " e ON e.id = x.event ORDER BY e.uid, x.day"),
    }
