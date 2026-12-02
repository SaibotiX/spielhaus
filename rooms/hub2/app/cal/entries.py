# rooms/hub2/app/cal/entries.py — the calendar's entries as the rest of
# the hub sees them: create, read, change and delete an entry or a
# series, and the exceptions of a series. Other features call create(),
# calendars() and default_calendar() (the dump import); the Week's routes,
# the importer and the API call the rest.
#
# Times are local wall time: a timed entry's start and end are naive
# datetimes (an aware one is converted to the hub's zone), a whole-day
# entry's are dates and its end is its last day (inclusive). Minutes are
# the finest unit. The checks: a title of 1 to 200 characters on one line,
# a place of at most 200 and notes of at most 2000 characters, a calendar
# that exists, years 1900 to 9000, an end after the start (a whole-day
# entry may end on its first day), at most 366 days long, a valid rule
# (rules.py). A refusal raises Invalid with one sentence. create() with a
# `uid` that exists changes nothing and answers (uid, False), so an import
# run twice adds nothing.

import datetime
import secrets

from core import db as dbmod

from cal import calendars as calmod
from cal import prefs, rules

TITLE_MAX = 200
PLACE_MAX = 200
NOTES_MAX = 2000
UID_MAX = 255
YEARS = (1900, 9000)
MAX_DAYS = 366
SOURCES = ("manual", "csv", "ics", "api", "dump")
_TIMED = "%Y-%m-%dT%H:%M"


class Invalid(ValueError):
    """A refused entry; str(error) and .sentence are one sentence;
    .field names the form field it belongs to."""

    def __init__(self, sentence, field="title"):
        super().__init__(sentence)
        self.sentence = sentence
        self.field = field


# --- texts and times -------------------------------------------------------------

def one_line(text):
    """Line breaks and tabs become spaces, other control characters go,
    the ends are trimmed."""
    text = str(text or "").replace("\r\n", " ").replace("\r", " ")
    text = text.replace("\n", " ").replace("\t", " ")
    return "".join(ch for ch in text
                   if not (ord(ch) < 32 or ord(ch) == 127)).strip()


def notes_text(text):
    """Line breaks kept (as LF), every other control character removed."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in text if ch == "\n" or
                   not (ord(ch) < 32 or ord(ch) == 127)).strip()


def stored(value):
    """The stored text of a date or a naive local datetime."""
    if isinstance(value, datetime.datetime):
        return value.strftime(_TIMED)
    return value.isoformat()


def parse_stored(text):
    """A date ("YYYY-MM-DD") or naive datetime ("YYYY-MM-DDTHH:MM")."""
    if text is None:
        return None
    if len(text) == 10:
        return datetime.date.fromisoformat(text)
    return datetime.datetime.strptime(text[:16], _TIMED)


def _year_ok(value):
    return YEARS[0] <= value.year <= YEARS[1]


def _local(value, tz):
    """A naive local datetime, minutes only."""
    if value.tzinfo is not None:
        value = value.astimezone(tz).replace(tzinfo=None)
    return value.replace(second=0, microsecond=0, fold=0)


def check_times(start, end, all_day, tz):
    """(start, end) checked: dates for a whole-day entry, naive local
    datetimes otherwise; raises Invalid."""
    if all_day:
        if isinstance(start, datetime.datetime):
            start = start.date()
        if isinstance(end, datetime.datetime):
            end = end.date()
        if end is None:
            end = start
        if not isinstance(start, datetime.date):
            raise Invalid("Give a date, like 2030-05-20.", "date")
        if not isinstance(end, datetime.date) or end < start:
            raise Invalid("The last day cannot be before the first day.",
                          "end_date")
    else:
        if not isinstance(start, datetime.datetime):
            raise Invalid("Give a start time, like 09:00, or tick Whole "
                          "day.", "start")
        if not isinstance(end, datetime.datetime):
            raise Invalid("Give an end time after the start time.", "end")
        start, end = _local(start, tz), _local(end, tz)
        if end <= start:
            raise Invalid("Give an end time after the start time.", "end")
    if not (_year_ok(start) and _year_ok(end)):
        raise Invalid("Give a date in the years 1900 to 9000.", "date")
    span = end - start
    days = span.days if isinstance(span, datetime.timedelta) else 0
    if days > MAX_DAYS:
        raise Invalid("An entry can be at most 366 days long.", "end_date")
    return start, end


def _day(value):
    return value.date() if isinstance(value, datetime.datetime) else value


def check_texts(title, place, notes):
    title = one_line(title)
    if not 1 <= len(title) <= TITLE_MAX:
        raise Invalid("Give it a title of 1 to 200 characters.", "title")
    place = one_line(place)
    if len(place) > PLACE_MAX:
        raise Invalid("The place can be at most 200 characters.", "place")
    notes = notes_text(notes)
    if len(notes) > NOTES_MAX:
        raise Invalid("The notes can be at most 2000 characters.", "notes")
    return title, place, notes


def check_uid(uid):
    if not isinstance(uid, str) or not uid or len(uid) > UID_MAX or any(
            ord(ch) < 33 or ord(ch) == 127 for ch in uid):
        raise Invalid("The entry's UID is not usable.", "uid")
    return uid


def new_uid():
    return "hub-" + secrets.token_hex(12)


def check(app, *, calendar, title, start, end, all_day=False, place="",
          notes="", rule=None, until=None):
    """The stored values of an entry, or Invalid. A weekly series whose
    start is not on one of its weekdays moves to the first one that is."""
    if calmod.get(app.db, calendar) is None:
        raise Invalid("Choose a calendar from the list.", "calendar")
    title, place, notes = check_texts(title, place, notes)
    start, end = check_times(start, end, bool(all_day), app.tz)
    try:
        rule, until = rules.normalise(rule, _day(start), until)
    except rules.RuleError as error:
        raise Invalid(str(error), "repeat") from None
    if rule is not None:
        first = rules.first_date(rule, _day(start))
        shift = first - _day(start)
        start, end = start + shift, end + shift
        if until is not None and until < first:
            raise Invalid("The repeat cannot end before the first date.",
                          "until")
    if until is not None and not _year_ok(until):
        raise Invalid("Give a date in the years 1900 to 9000.", "until")
    return {"calendar": calendar, "title": title, "place": place,
            "notes": notes, "start": stored(start), "end": stored(end),
            "all_day": 1 if all_day else 0, "rule": rules.as_json(rule),
            "until": until.isoformat() if until else None}


def check_exceptions(items, all_day, tz):
    """Exceptions given to create(): [{day, kind skip|change, start, end,
    title, place, notes}] as stored rows; raises Invalid."""
    found = {}
    for item in items or []:
        day = item.get("day")
        if isinstance(day, str):
            try:
                day = datetime.date.fromisoformat(day[:10])
            except ValueError:
                raise Invalid("An exception's date is not a date.",
                              "repeat") from None
        day = _day(day)
        if not isinstance(day, datetime.date) or not _year_ok(day):
            raise Invalid("An exception's date is not a date.", "repeat")
        kind = item.get("kind", "skip")
        row = {"day": day.isoformat(), "kind": kind, "start": None,
               "end": None, "title": None, "place": None, "notes": None}
        if kind == "change":
            if item.get("start") is not None:
                start, end = check_times(item.get("start"), item.get("end"),
                                         all_day, tz)
                row.update(start=stored(start), end=stored(end))
            for name, limit in (("title", TITLE_MAX), ("place", PLACE_MAX),
                                ("notes", NOTES_MAX)):
                if item.get(name) is not None:
                    text = (notes_text if name == "notes" else one_line)(
                        item[name])
                    if len(text) > limit or (name == "title" and not text):
                        raise Invalid("An exception's text is too long.",
                                      "repeat")
                    row[name] = text
        elif kind != "skip":
            raise Invalid("An exception is a skip or a change.", "repeat")
        found[row["day"]] = row
    return list(found.values())


# --- the API other features call ---------------------------------------------------

def calendars(app):
    """[{slug, name, colour, hidden}] in the user's order."""
    return [{"slug": row["slug"], "name": row["name"],
             "colour": row["colour"], "hidden": bool(row["hidden"])}
            for row in calmod.listing(app.db)]


def default_calendar(app):
    """The slug new entries go to (Settings, else the first calendar)."""
    return prefs.default_calendar(app)


def _now(app):
    return dbmod.utc_now_text(app.wall_clock())


def _insert_exceptions_tx(tx, event_id, rows):
    for row in rows:
        tx.execute("INSERT INTO event_exceptions (event, day, kind, start, "
                   "\"end\", title, place, notes) VALUES (?, ?, ?, ?, ?, ?, "
                   "?, ?) ON CONFLICT (event, day) DO UPDATE SET kind = "
                   "excluded.kind, start = excluded.start, \"end\" = "
                   "excluded.\"end\", title = excluded.title, place = "
                   "excluded.place, notes = excluded.notes",
                   (event_id, row["day"], row["kind"], row["start"],
                    row["end"], row["title"], row["place"], row["notes"]))


def create(app, *, calendar, title, start, end, all_day=False, place="",
           notes="", rule=None, until=None, source="manual", uid=None,
           exceptions=None):
    """A new entry or series; returns (uid, created). A given `uid` that
    exists returns (uid, False) and changes nothing. `exceptions` (a
    series' skipped or changed dates, as an ICS import reads them) is
    optional. Raises Invalid."""
    values = check(app, calendar=calendar, title=title, start=start, end=end,
                   all_day=all_day, place=place, notes=notes, rule=rule,
                   until=until)
    uid = check_uid(uid) if uid is not None else new_uid()
    extra = check_exceptions(exceptions, bool(all_day), app.tz) \
        if values["rule"] else []
    if source not in SOURCES:
        source = "api"
    now = _now(app)
    with app.db.write() as tx:
        cur = tx.execute(
            "INSERT INTO events (uid, calendar, title, place, notes, start, "
            "\"end\", all_day, rule, until, source, created, updated) VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (uid) DO "
            "NOTHING",
            (uid, values["calendar"], values["title"], values["place"],
             values["notes"], values["start"], values["end"],
             values["all_day"], values["rule"], values["until"], source, now,
             now))
        if cur.rowcount != 1:
            return uid, False
        _insert_exceptions_tx(tx, cur.lastrowid, extra)
    return uid, True


# --- reading ---------------------------------------------------------------------

def _event(row):
    """A stored row as a dict with its parsed fields added."""
    event = dict(row)
    event["start_value"] = parse_stored(event["start"])
    event["end_value"] = parse_stored(event["end"])
    event["rule_value"] = rules.from_json(event["rule"])
    event["until_value"] = (datetime.date.fromisoformat(event["until"])
                            if event["until"] else None)
    return event


def get(app, uid):
    """The event with this uid (with "exceptions": day -> row), or None."""
    row = app.db.one("SELECT * FROM events WHERE uid = ?", (uid,))
    if row is None:
        return None
    event = _event(row)
    event["exceptions"] = exceptions_of(app.db, event["id"])
    return event


def exceptions_of(db, event_id):
    return {row["day"]: dict(row) for row in db.rows(
        "SELECT * FROM event_exceptions WHERE event = ? ORDER BY day",
        (event_id,))}


def events_from_rows(rows):
    return [_event(row) for row in rows]


# --- changing --------------------------------------------------------------------

def update(app, uid, values, keep_exceptions=True):
    """Replace an event's fields with checked `values` (check())."""
    with app.db.write() as tx:
        tx.execute("UPDATE events SET calendar = ?, title = ?, place = ?, "
                   "notes = ?, start = ?, \"end\" = ?, all_day = ?, rule = ?, "
                   "until = ?, updated = ? WHERE uid = ?",
                   (values["calendar"], values["title"], values["place"],
                    values["notes"], values["start"], values["end"],
                    values["all_day"], values["rule"], values["until"],
                    _now(app), uid))
        if not keep_exceptions or not values["rule"]:
            tx.execute("DELETE FROM event_exceptions WHERE event = (SELECT "
                       "id FROM events WHERE uid = ?)", (uid,))


def delete(app, uid):
    with app.db.write() as tx:
        cur = tx.execute("DELETE FROM events WHERE uid = ?", (uid,))
    app.db.checkpoint()
    return cur.rowcount == 1


def set_exception(app, event, day, kind, start=None, end=None, title=None,
                  place=None, notes=None):
    """Skip one occurrence (kind "skip") or change it (kind "change" with
    the new values; None keeps the series' value)."""
    row = {"day": day.isoformat(), "kind": kind,
           "start": stored(start) if start is not None else None,
           "end": stored(end) if end is not None else None,
           "title": title, "place": place, "notes": notes}
    with app.db.write() as tx:
        _insert_exceptions_tx(tx, event["id"], [row])
        tx.execute("UPDATE events SET updated = ? WHERE id = ?",
                   (_now(app), event["id"]))


def end_before(app, event, day):
    """"This and following" on delete: the series ends the day before
    `day`; when `day` is its first date the whole series goes."""
    first = _day(event["start_value"])
    if day <= first:
        return delete(app, event["uid"])
    rule = dict(event["rule_value"])
    rule.pop("count", None)
    until = day - rules.ONE_DAY
    with app.db.write() as tx:
        tx.execute("UPDATE events SET rule = ?, until = ?, updated = ? "
                   "WHERE id = ?", (rules.as_json(rule), until.isoformat(),
                                    _now(app), event["id"]))
        tx.execute("DELETE FROM event_exceptions WHERE event = ? AND day >= ?",
                   (event["id"], day.isoformat()))
    return True


def split(app, event, day, values):
    """"This and following" on edit: the old series ends before `day` and
    a new event with checked `values` starts; a count is shared out (the
    new series gets what is left). Exceptions from `day` on move to the new
    series when its first date is still `day`. Returns the new uid."""
    old_rule = event["rule_value"]
    first = _day(event["start_value"])
    new_rule = rules.from_json(values["rule"])
    if new_rule is not None and new_rule.get("count") and \
            old_rule.get("count") == new_rule.get("count"):
        left = new_rule["count"] - rules.count_before(
            old_rule, event["until_value"], first, day)
        new_rule["count"] = max(1, left)
        values = dict(values, rule=rules.as_json(new_rule))
    uid = new_uid()
    now = _now(app)
    kept_rule = dict(old_rule)
    kept_rule.pop("count", None)
    until = day - rules.ONE_DAY
    starts_same = values["start"][:10] == day.isoformat()
    with app.db.write() as tx:
        cur = tx.execute(
            "INSERT INTO events (uid, calendar, title, place, notes, start, "
            "\"end\", all_day, rule, until, source, created, updated) VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uid, values["calendar"], values["title"], values["place"],
             values["notes"], values["start"], values["end"],
             values["all_day"], values["rule"], values["until"], "manual",
             now, now))
        if starts_same and values["rule"]:
            tx.execute("UPDATE event_exceptions SET event = ? WHERE event = ? "
                       "AND day >= ?", (cur.lastrowid, event["id"],
                                        day.isoformat()))
        tx.execute("DELETE FROM event_exceptions WHERE event = ? AND day >= ?",
                   (event["id"], day.isoformat()))
        tx.execute("UPDATE events SET rule = ?, until = ?, updated = ? WHERE "
                   "id = ?", (rules.as_json(kept_rule), until.isoformat(),
                              now, event["id"]))
    return uid
