# rooms/hub2/app/cal/export.py — the calendar as an iCalendar file: every
# entry of one calendar, or of all of them. A plain entry is one VEVENT; a
# series is its VEVENT with an RRULE (FREQ, INTERVAL, BYDAY for a weekly
# one, COUNT or UNTIL) and one EXDATE per skipped date, followed by one
# VEVENT with RECURRENCE-ID per changed date. Times are written as wall
# time with TZID=<the hub's zone> (UTC when the zone is UTC), a whole
# day as a DATE with the exclusive end iCalendar wants. The UIDs are the
# hub's, so importing an export into the hub again adds nothing.

import datetime

from core import timeutil

from cal import entries, icstext, rules

PRODID = "-//Spielhaus//hub calendar//EN"
FREQ_NAMES = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY",
              "yearly": "YEARLY"}
ONE_DAY = datetime.timedelta(days=1)


def _times(start, end, tz_name):
    """The DTSTART and DTEND lines of an occurrence."""
    if not isinstance(start, datetime.datetime):
        end = end + ONE_DAY              # iCalendar's end is exclusive
    params, text = icstext.write_value(start, tz_name)
    lines = [icstext.line("DTSTART", text, params)]
    params, text = icstext.write_value(end, tz_name)
    lines.append(icstext.line("DTEND", text, params))
    return lines


def _texts(title, place, notes):
    lines = [icstext.line("SUMMARY", icstext.escape(title))]
    if place:
        lines.append(icstext.line("LOCATION", icstext.escape(place)))
    if notes:
        lines.append(icstext.line("DESCRIPTION", icstext.escape(notes)))
    return lines


def rrule(rule, until, all_day, tz):
    """The RRULE value of a rule in normal form."""
    parts = ["FREQ=" + FREQ_NAMES[rule["freq"]]]
    if rule["interval"] != 1:
        parts.append("INTERVAL=%d" % rule["interval"])
    if rule["freq"] == "weekly":
        parts.append("BYDAY=" + ",".join(rules.WEEKDAY_CODES[d]
                                         for d in rule["weekdays"]))
    if rule.get("count"):
        parts.append("COUNT=%d" % rule["count"])
    if until is not None:
        if all_day:
            parts.append("UNTIL=" + timeutil.ical_date(until))
        else:   # the end of the last day, as the UTC instant RFC 5545 asks
            parts.append("UNTIL=" + timeutil.ical_utc(
                timeutil.local_to_utc(until, "23:59:59", tz)))
    return ";".join(parts)


def _stamp(event):
    return timeutil.ical_utc(timeutil.parse_utc_text(event["updated"]))


def _original(event, day):
    """The unchanged start and end of the series' occurrence on `day`."""
    start, end = event["start_value"], event["end_value"]
    if isinstance(start, datetime.datetime):
        moved = datetime.datetime.combine(day, start.time())
    else:
        moved = day
    return moved, moved + (end - start)


def event_lines(event, exceptions, tz_name, tz):
    """The VEVENT lines of one event and its changed dates."""
    all_day = bool(event["all_day"])
    uid = icstext.line("UID", icstext.escape(event["uid"]))
    lines = ["BEGIN:VEVENT", uid, icstext.line("DTSTAMP", _stamp(event))]
    lines += _times(event["start_value"], event["end_value"], tz_name)
    lines += _texts(event["title"], event["place"], event["notes"])
    rule = event["rule_value"]
    changed = []
    if rule is not None:
        lines.append(icstext.line("RRULE", rrule(rule, event["until_value"],
                                                 all_day, tz)))
        for key in sorted(exceptions):
            exception = exceptions[key]
            day = datetime.date.fromisoformat(key)
            original = _original(event, day)[0]
            if exception["kind"] == "skip":
                params, text = icstext.write_value(original, tz_name)
                lines.append(icstext.line("EXDATE", text, params))
            else:
                changed.append((day, original, exception))
    lines.append("END:VEVENT")
    for day, original, exception in changed:
        start, end = _original(event, day)
        if exception["start"]:
            start = entries.parse_stored(exception["start"])
            end = entries.parse_stored(exception["end"])
        params, text = icstext.write_value(original, tz_name)
        lines += ["BEGIN:VEVENT", uid, icstext.line("DTSTAMP", _stamp(event)),
                  icstext.line("RECURRENCE-ID", text, params)]
        lines += _times(start, end, tz_name)
        lines += _texts(*[exception[name] if exception[name] is not None
                          else event[name]
                          for name in ("title", "place", "notes")])
        lines.append("END:VEVENT")
    return lines


def calendar_text(app, slug=None, name="Hub"):
    """The whole iCalendar text of one calendar (its slug) or of all."""
    if slug is None:
        rows = app.db.rows("SELECT * FROM events ORDER BY start, id")
    else:
        rows = app.db.rows("SELECT * FROM events WHERE calendar = ? ORDER BY "
                           "start, id", (slug,))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:" + PRODID,
             "CALSCALE:GREGORIAN",
             icstext.line("X-WR-CALNAME", icstext.escape(name))]
    if app.tz_name != "UTC":
        lines.append(icstext.line("X-WR-TIMEZONE", app.tz_name))
    for event in entries.events_from_rows(rows):
        lines += event_lines(event, entries.exceptions_of(app.db, event["id"])
                             if event["rule"] else {}, app.tz_name, app.tz)
    lines.append("END:VCALENDAR")
    return icstext.serialise(lines)
