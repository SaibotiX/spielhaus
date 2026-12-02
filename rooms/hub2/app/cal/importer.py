# rooms/hub2/app/cal/importer.py — calendar files into entries: which
# kind a file is (sniff), an iCalendar file read into entries
# (parse_ics), a CSV file (parse_csv, in csvread.py) and the entries
# stored into a calendar (apply). The import page, the API and the dump
# import call these.
#
# A ParseResult holds `entries`, dicts of create()'s keyword arguments
# (without calendar, with uid), `refused`, a list of (line or index,
# sentence), and per entry its line (`lines`) and the calendar its row
# names, if any (`calendar_names`; a CSV column). Imports are idempotent:
# every entry carries a uid (the file's own, or a hash of the row), and
# create() leaves an existing uid alone, so the same file twice adds
# nothing.
#
# iCalendar: every VEVENT with a DTSTART is read. DATE values are whole
# days (DTEND exclusive), DATE-TIME values are turned into the hub's
# wall time (UTC, TZID by its IANA name or its VTIMEZONE's X-LIC-LOCATION,
# floating as it is). RRULE with FREQ, INTERVAL, COUNT, UNTIL and, for a
# weekly rule, plain BYDAY weekdays; any other rule part refuses that
# event with a sentence, because importing it wrongly would be worse.
# EXDATE skips dates; a VEVENT with RECURRENCE-ID changes one date (or
# skips it when its STATUS is CANCELLED).

import datetime
import hashlib

from core import pages, timeutil

from cal import calendars as calmod
from cal import csvread, entries, icstext, parsed, rules

MAX_EVENTS = 5000
DEFAULT_MINUTES = 60
FREQS = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "monthly",
         "YEARLY": "yearly"}
_IGNORED_PARTS = ("WKST",)
STARTED = {"tz": None}          # the zone of the app started last


ParseResult = parsed.ParseResult
decode = parsed.decode


def sniff(data, filename=""):
    """"ics", "csv" or None (not a calendar file), by the content; the
    file name only settles an iCalendar body without its VCALENDAR."""
    text = decode(data or b"")
    if text is None:
        return None
    head = text.lstrip()[:15].upper()
    if head == "BEGIN:VCALENDAR":
        return "ics"
    if (filename or "").lower().endswith(".ics") and \
            "BEGIN:VEVENT" in text.upper():
        return "ics"
    if csvread.header_kind(text) is not None:
        return "csv"
    return None


def parse_csv(data):
    return csvread.parse(data)


# --- iCalendar ---------------------------------------------------------------------

def _uid_of(event):
    uid = event.text("UID").strip()
    if uid:
        return uid
    seed = "\x1f".join(prop.name + ":" + prop.value for prop in event.props
                       if prop.name in ("DTSTART", "DTEND", "SUMMARY",
                                        "LOCATION"))
    return "ics-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def _rule(text, zones, start):
    """(rule dict, until date or None) of an RRULE value; raises
    ValueError with the sentence for a rule part the hub cannot keep."""
    parts = {}
    for item in text.strip().split(";"):
        if "=" in item:
            key, value = item.split("=", 1)
            parts[key.strip().upper()] = value.strip()
    freq = FREQS.get(parts.pop("FREQ", "").upper())
    if freq is None:
        raise ValueError("its repeat rule has no daily, weekly, monthly or "
                         "yearly frequency")
    rule = {"freq": freq, "interval": 1}
    if "INTERVAL" in parts:
        rule["interval"] = int(parts.pop("INTERVAL"))
    if "COUNT" in parts:
        rule["count"] = int(parts.pop("COUNT"))
    until = None
    if "UNTIL" in parts:
        value = zones.value(parts.pop("UNTIL"))
        until = value.date() if isinstance(value, datetime.datetime) \
            else value
    day = start.date() if isinstance(start, datetime.datetime) else start
    byday = parts.pop("BYDAY", None)
    if byday is not None:
        codes = [code.strip().upper() for code in byday.split(",")]
        if freq != "weekly" or any(code not in rules.WEEKDAY_CODES
                                   for code in codes):
            raise ValueError("its repeat rule uses BYDAY=%s, which the hub "
                             "cannot keep" % byday[:20])
        rule["weekdays"] = [rules.WEEKDAY_CODES.index(c) for c in codes]
    if parts.get("BYMONTHDAY") == str(day.day) and freq in ("monthly",
                                                            "yearly"):
        parts.pop("BYMONTHDAY")
    if parts.get("BYMONTH") == str(day.month) and freq == "yearly":
        parts.pop("BYMONTH")
    for key in _IGNORED_PARTS:
        parts.pop(key, None)
    if parts:
        raise ValueError("its repeat rule uses %s, which the hub cannot "
                         "keep" % ", ".join(sorted(parts))[:40])
    return rule, until


def _span(event, zones):
    """(start, end, all_day) of a VEVENT: dates with an inclusive end for
    a whole day; raises ValueError."""
    start = zones.prop(event.first("DTSTART"))
    if start is None:
        raise ValueError("it has no start (DTSTART)")
    end = zones.prop(event.first("DTEND"))
    all_day = not isinstance(start, datetime.datetime)
    if end is None and event.first("DURATION") is not None:
        end = start + timeutil.parse_duration(event.text("DURATION"))
    if all_day:
        if end is None:
            return start, start, True
        if isinstance(end, datetime.datetime):
            end = end.date()
        return start, max(start, end - rules.ONE_DAY), True
    if end is None or end <= start:
        end = start + datetime.timedelta(minutes=DEFAULT_MINUTES)
    if not isinstance(end, datetime.datetime):
        raise ValueError("its start is a time but its end is a date")
    return start, end, False


def _texts(event):
    return {"title": entries.one_line(event.text("SUMMARY")) or "(no title)",
            "place": event.text("LOCATION"),
            "notes": event.text("DESCRIPTION")}


def _master(event, zones):
    start, end, all_day = _span(event, zones)
    entry = dict(_texts(event), start=start, end=end, all_day=all_day,
                 source="ics", uid=_uid_of(event))
    rrule = event.first("RRULE")
    if rrule is not None:
        entry["rule"], entry["until"] = _rule(rrule.value, zones, start)
        skips = []
        for prop in event.all("EXDATE"):
            for value in zones.many(prop):
                day = value.date() if isinstance(value, datetime.datetime) \
                    else value
                skips.append({"day": day, "kind": "skip"})
        entry["exceptions"] = skips
    return entry


def _override(event, zones, master):
    """The exception a VEVENT with RECURRENCE-ID makes of its master."""
    value = zones.prop(event.first("RECURRENCE-ID"))
    day = value.date() if isinstance(value, datetime.datetime) else value
    if event.text("STATUS").strip().upper() == "CANCELLED":
        return {"day": day, "kind": "skip"}
    found = {"day": day, "kind": "change"}
    if event.first("DTSTART") is not None:
        start, end, _all_day = _span(event, zones)
        original = master["start"]
        if isinstance(original, datetime.datetime):
            original = datetime.datetime.combine(day, original.time())
        else:
            original = day
        if start != original or end - start != master["end"] - master["start"]:
            found.update(start=start, end=end)
    for name, text in _texts(event).items():
        if text != master[name]:
            found[name] = text
    return found


def operator_zone():
    """The zone the operator set (TZ): the app answering on this thread, else the app
    started last (FEATURE.start records it), else UTC."""
    app = getattr(pages._REQUEST, "app", None)    # set by main.py per request
    if app is not None and getattr(app, "tz", None) is not None:
        return app.tz
    return STARTED["tz"] or timeutil.zone("UTC")


def parse_ics(data, tz=None):
    """A ParseResult of an iCalendar file's VEVENTs, its times in the
    hub's wall time (`tz`, by default operator_zone())."""
    result = ParseResult()
    result.kind = "ics"
    text = decode(data or b"")
    if text is None:
        result.refuse(1, "The file is not text.")
        return result
    try:
        root = icstext.parse(text)
    except icstext.IcsError as error:
        result.refuse(1, str(error))
        return result
    return _read_events(result, root, icstext.Zones(tz or operator_zone(),
                                                    root))


def _read_events(result, root, zones):
    events = list(root.walk("VEVENT"))
    if not events:
        result.refuse(1, "The file holds no events (VEVENT).")
        return result
    if len(events) > MAX_EVENTS:
        result.refuse(1, "The file holds more than %d events; split it."
                      % MAX_EVENTS)
        return result
    masters, overrides = {}, []
    for event in events:
        if event.first("RECURRENCE-ID") is not None:
            overrides.append(event)
            continue
        uid = _uid_of(event)
        if uid in masters:
            result.refuse(event.line, "The event on line %d has the same UID "
                          "as an earlier one; left out." % event.line)
            continue
        if event.text("STATUS").strip().upper() == "CANCELLED":
            result.refuse(event.line, "The event on line %d is cancelled; "
                          "left out." % event.line)
            continue
        try:
            masters[uid] = (_master(event, zones), event.line)
        except ValueError as error:
            result.refuse(event.line, "The event on line %d was left out: "
                          "%s." % (event.line, str(error).rstrip(".")))
    for event in overrides:
        found = masters.get(_uid_of(event))
        if found is None or "rule" not in found[0]:
            result.refuse(event.line, "The changed date on line %d belongs "
                          "to no repeating event of the file; left out."
                          % event.line)
            continue
        try:
            found[0]["exceptions"].append(_override(event, zones, found[0]))
        except ValueError as error:
            result.refuse(event.line, "The changed date on line %d was left "
                          "out: %s." % (event.line, str(error).rstrip(".")))
    for entry, line in masters.values():
        result.add(entry, line)
    return result


# --- storing ---------------------------------------------------------------------

def apply(app, result, calendar=None):
    """Store a ParseResult's entries: each into the calendar its row
    names when that exists, else into `calendar` (default: Settings'
    default calendar). Entries create() refuses are added to
    result.refused. Returns {"added", "existing", "refused"}."""
    target = calendar or entries.default_calendar(app)
    added = existing = 0
    known = {}
    for index, entry in enumerate(result.entries):
        name = result.calendar_names[index] if index < len(
            result.calendar_names) else ""
        slug = target
        if name:
            if name not in known:
                row = calmod.find(app.db, name)
                known[name] = row["slug"] if row else target
            slug = known[name]
        try:
            _uid, created = entries.create(app, calendar=slug, **entry)
        except entries.Invalid as error:
            line = result.lines[index] if index < len(result.lines) \
                else index + 1
            result.refuse(line, "Line %d was left out: %s" % (
                line, error.sentence))
            continue
        if created:
            added += 1
        else:
            existing += 1
    return {"added": added, "existing": existing,
            "refused": len(result.refused)}
