# rooms/hub2/app/cal/prefs.py — the calendar's own Settings values (the
# fold "Calendar" on /hub/settings) and how the feature reads them:
#   day_start, day_end   the hours the Week shows (entries outside still
#                        show; the grid grows to fit them); an end of 00:00
#                        means midnight; a start not before the end gives
#                        the defaults
#   default_calendar     the calendar a new entry starts in; "" or a slug
#                        that no longer exists means the first calendar
#   default_minutes      the length of a new entry made with "+" or a tap
# The week always starts on Monday (no setting).
#
# default_calendar is a choice whose choices are the calendars as they are
# now, so its Definition reads them from the app answering the request
# (core.pages records it per thread). Its check accepts "" and any
# slug-shaped word, so a value read outside a request is never thrown
# away; default_calendar() checks that the calendar still exists.

from core import pages, settings

from cal import calendars

DEFAULT_START = "08:00"
DEFAULT_END = "20:00"
FIRST_LABEL = "The first calendar"


def _request_db():
    """The database of the app answering on this thread, or None."""
    app = getattr(pages._REQUEST, "app", None)    # set by main.py per request
    return getattr(app, "db", None)


class CalendarChoice(settings.Definition):
    """A choice among the calendars that exist when the page is drawn."""

    def __init__(self, key, label, hint=""):
        super().__init__(key, "choice", "", label, hint=hint)

    @property
    def choices(self):
        db = _request_db()
        rows = calendars.listing(db) if db is not None else []
        return ("",) + tuple(row["slug"] for row in rows)

    @choices.setter
    def choices(self, value):
        """Definition.__init__ assigns the static choices; they are not
        used, the property reads the calendars."""

    def choice_label(self, choice):
        if not choice:
            return FIRST_LABEL
        db = _request_db()
        row = calendars.get(db, choice) if db is not None else None
        return row["name"] if row else choice

    def validate(self, text):
        if not isinstance(text, str):
            return None
        text = text.strip()
        if text == "" or calendars.SLUG_RE.fullmatch(text):
            db = _request_db()
            if text and db is not None and calendars.get(db, text) is None:
                return None
            return text
        return None

    def range_text(self):
        return "one of the calendars"


DEFINITIONS = [
    settings.Definition("day_start", "time", DEFAULT_START,
                        "Week shows from",
                        hint="The first hour the Week shows."),
    settings.Definition("day_end", "time", DEFAULT_END, "Week shows until",
                        hint="The last hour; 00:00 is midnight. Entries "
                             "outside these hours still show."),
    CalendarChoice("default_calendar", "Default calendar for new entries"),
    settings.Definition("default_minutes", "int", "60",
                        "Default length of a new entry (minutes)", min=15,
                        max=720),
]


def window(app):
    """The hours the Week shows as ("HH:MM", "HH:MM")."""
    start = app.settings.value("cal", "day_start")
    end = app.settings.value("cal", "day_end")
    if end != "00:00" and start >= end:
        return DEFAULT_START, DEFAULT_END
    return start, end


def default_minutes(app):
    return app.settings.int_value("cal", "default_minutes")


def default_calendar(app):
    """The slug of the calendar new entries start in: the setting when it
    names a calendar, else the first calendar, else ""."""
    chosen = app.db.setting_get("cal.default_calendar") or ""
    if chosen and calendars.get(app.db, chosen) is not None:
        return chosen
    rows = calendars.listing(app.db)
    return rows[0]["slug"] if rows else ""
