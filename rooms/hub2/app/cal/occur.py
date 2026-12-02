# rooms/hub2/app/cal/occur.py — the occurrences of entries in a range of
# local dates: a plain entry is one occurrence, a series is expanded at
# read time (rules.py; never stored as rows) and its exceptions applied
# (a skipped date goes, a changed one takes its new time, title, place
# or notes, and a change that moved an occurrence into the range from
# outside it is found too). Also one occurrence by uid and date, and the
# search over title, place and notes.
#
# An occurrence is a dict: uid, event_id, calendar, title, place, notes,
# all_day, start and end (naive local datetimes, or dates with an
# inclusive end), day (the original date: the key of an occurrence of a
# series), repeating, changed, rule and until. A series' wall time is put
# on each date and then passed through core.timeutil's rules: a wall time
# in the spring gap moves forward by the gap, a repeated one is the first.

import datetime

from core import timeutil

from cal import entries, rules

ONE_DAY = datetime.timedelta(days=1)
SEARCH_MAX = 200
_LOOKBACK = datetime.timedelta(days=entries.MAX_DAYS + 1)

# The events that may have an occurrence in first..last: a plain entry
# that overlaps it, and every series that starts before its end and
# whose until is not long before it.
_CANDIDATES = ("SELECT e.* FROM events e JOIN calendars c ON c.slug = "
               "e.calendar WHERE (c.hidden = 0 OR ?) AND substr(e.start, 1, "
               "10) <= ? AND (e.rule IS NOT NULL OR substr(e.\"end\", 1, 10) "
               ">= ?) AND (e.until IS NULL OR e.until >= ?) ORDER BY e.start, "
               "e.id")
_CANDIDATE_EXCEPTIONS = (
    "SELECT x.* FROM event_exceptions x JOIN events e ON e.id = x.event "
    "JOIN calendars c ON c.slug = e.calendar WHERE e.rule IS NOT NULL AND "
    "(c.hidden = 0 OR ?) AND substr(e.start, 1, 10) <= ? AND (e.until IS "
    "NULL OR e.until >= ?)")


def day_of(value):
    """The local date of a date or a naive datetime."""
    return value.date() if isinstance(value, datetime.datetime) else value


_day = day_of


def last_day(start, end):
    """The last local date an occurrence covers (a timed one ending at
    midnight does not cover the next day)."""
    if not isinstance(end, datetime.datetime):
        return end
    last = end.date()
    if end.time() == datetime.time(0, 0) and last > start.date():
        last -= ONE_DAY
    return last


def wall(value, tz):
    """A naive local datetime as it really happens on the clock (a time in
    the spring gap moves forward); a date stays a date."""
    if not isinstance(value, datetime.datetime):
        return value
    instant = timeutil.local_naive_to_utc(value, tz)
    return instant.astimezone(timeutil.zone(tz)).replace(tzinfo=None)


def _occurrence(event, day, start, end, exception, tz):
    occ = {"uid": event["uid"], "event_id": event["id"],
           "calendar": event["calendar"], "title": event["title"],
           "place": event["place"], "notes": event["notes"],
           "all_day": bool(event["all_day"]), "day": day,
           "repeating": event["rule_value"] is not None, "changed": False,
           "rule": event["rule_value"], "until": event["until_value"],
           "source": event.get("source", "")}
    if exception is not None:
        occ["changed"] = True
        if exception["start"]:
            start = entries.parse_stored(exception["start"])
            end = entries.parse_stored(exception["end"])
        for name in ("title", "place", "notes"):
            if exception[name] is not None:
                occ[name] = exception[name]
    occ["start"], occ["end"] = wall(start, tz), wall(end, tz)
    return occ


def _overlaps(occ, first, last):
    return _day(occ["start"]) <= last and \
        last_day(occ["start"], occ["end"]) >= first


def unchanged(event, day):
    """The unchanged start and end of the series' occurrence on `day`."""
    start, end = event["start_value"], event["end_value"]
    if isinstance(start, datetime.datetime):
        moved = datetime.datetime.combine(day, start.time())
    else:
        moved = day
    return moved, moved + (end - start)


def expand(event, exceptions, first, last, tz):
    """The occurrences of one event (a row dict from entries) that overlap
    first..last, at most rules.MAX_OCCURRENCES."""
    start = event["start_value"]
    span = (_day(event["end_value"]) - _day(start)).days
    rule, until = event["rule_value"], event["until_value"]
    originals = rules.days_between(rule, until, _day(start),
                                   first - datetime.timedelta(days=span),
                                   last)
    found = []
    for day in originals:
        exception = exceptions.get(day.isoformat()) if rule else None
        if exception is not None and exception["kind"] == "skip":
            continue
        occ_start, occ_end = unchanged(event, day)
        occ = _occurrence(event, day, occ_start, occ_end, exception, tz)
        if _overlaps(occ, first, last):
            found.append(occ)
    if rule:
        shown = {occ["day"] for occ in found} | set(originals)
        for key, exception in exceptions.items():
            day = datetime.date.fromisoformat(key)
            if exception["kind"] != "change" or not exception["start"] or \
                    day in shown:
                continue
            occ = _occurrence(event, day, None, None, exception, tz)
            if _overlaps(occ, first, last) and \
                    rules.is_day_of(rule, until, _day(start), day):
                found.append(occ)
    return found


def sort_key(occ):
    start = occ["start"]
    clock = start.strftime("%H:%M") if isinstance(start, datetime.datetime) \
        else ""
    return (_day(start), not occ["all_day"], clock, occ["title"], occ["uid"])


def between(app, first, last, include_hidden=False):
    """Every occurrence overlapping the local dates first..last, sorted;
    the entries of hidden calendars only with `include_hidden`."""
    hidden = 1 if include_hidden else 0
    early = (first - _LOOKBACK).isoformat()
    rows = app.db.rows(_CANDIDATES, (hidden, last.isoformat(),
                                     first.isoformat(), early))
    by_event = {}
    for row in app.db.rows(_CANDIDATE_EXCEPTIONS,
                           (hidden, last.isoformat(), early)):
        by_event.setdefault(row["event"], {})[row["day"]] = dict(row)
    found = []
    for event in entries.events_from_rows(rows):
        found.extend(expand(event, by_event.get(event["id"], {}), first,
                            last, app.tz))
    found.sort(key=sort_key)
    return found


def occurrence(app, uid, day=None):
    """(event, occurrence) for an entry's page: the occurrence of a series
    on its original date `day` (None when it is no date of the series or
    was skipped), the only one of a plain entry. (None, None) when there
    is no such entry."""
    event = entries.get(app, uid)
    if event is None:
        return None, None
    start = event["start_value"]
    if event["rule_value"] is None:
        end = event["end_value"]
        return event, _occurrence(event, _day(start), start, end, None,
                                  app.tz)
    day = day or _day(start)
    if not rules.is_day_of(event["rule_value"], event["until_value"],
                           _day(start), day):
        return event, None
    exception = event["exceptions"].get(day.isoformat())
    if exception is not None and exception["kind"] == "skip":
        return event, None
    occ_start, occ_end = unchanged(event, day)
    return event, _occurrence(event, day, occ_start, occ_end, exception,
                              app.tz)


def next_occurrence(app, event, today):
    """The first occurrence from `today` on within two years, else the
    first of all (a finished series), or None (every date skipped)."""
    soon = expand(event, event.get("exceptions", {}), today,
                  today + datetime.timedelta(days=731), app.tz)
    if soon:
        return min(soon, key=sort_key)
    first = _day(event["start_value"])
    early = expand(event, event.get("exceptions", {}), first,
                   first + datetime.timedelta(days=731), app.tz)
    return min(early, key=sort_key) if early else None


def search(app, text, today):
    """[(event, its next occurrence or None)] whose title, place or notes
    (or a changed occurrence's) hold `text`, compared without case; at
    most SEARCH_MAX, the soonest first."""
    needle = entries.one_line(text).casefold()
    if not needle:
        return []
    hits = {}
    for row in app.db.rows("SELECT * FROM events ORDER BY start, id"):
        if any(needle in (row[name] or "").casefold()
               for name in ("title", "place", "notes")):
            hits[row["id"]] = row
    for row in app.db.rows("SELECT e.* FROM events e JOIN event_exceptions x "
                           "ON x.event = e.id WHERE x.kind = 'change'"):
        if row["id"] in hits:
            continue
        for ex in app.db.rows("SELECT title, place, notes FROM "
                              "event_exceptions WHERE event = ?",
                              (row["id"],)):
            if any(needle in (ex[name] or "").casefold()
                   for name in ("title", "place", "notes")):
                hits[row["id"]] = row
    found = []
    for event in entries.events_from_rows(list(hits.values())):
        event["exceptions"] = entries.exceptions_of(app.db, event["id"])
        found.append((event, next_occurrence(app, event, today)))
    found.sort(key=lambda pair: (
        pair[1] is None or _day(pair[1]["start"]) < today,
        sort_key(pair[1]) if pair[1] else (datetime.date.max,)))
    return found[:SEARCH_MAX]
