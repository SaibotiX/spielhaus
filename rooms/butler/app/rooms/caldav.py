# rooms/butler/app/rooms/caldav.py — the calendar room (Radicale, spoken
# to in CalDAV): the user's calendars and reminder lists, what is in them
# between two days, and a new entry or reminder. Any CalDAV client of the
# user syncs with the same collections, so what the butler adds shows
# there within minutes.
#
# A new entry is written with If-None-Match: *, so it can never replace an
# existing one, and a timed entry is written as floating local time (no
# zone), so a CalDAV client shows it at that hour wherever it is. An alert
# asked for with it is an alarm inside the entry (rooms/caldavtext.py).
# Nothing in this file changes or deletes an entry: that is rooms/caldavcare.py
# (change, done, delete), which names an entry by the handle its row
# carries here. Behind a handle are the entry's file name in its calendar
# and its ETag, the room's mark of the version that was listed; neither
# is shown. Answers are read with the standard library's XML parser (they
# come from the house's own server); request bodies are fixed text with
# the few values escaped. The iCalendar text itself is read and written
# in rooms/caldavtext.py.

import datetime
import re
import secrets
import urllib.parse
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from core import client as clientmod
from core import shape
from core.opkit import Op, Refused

from rooms.caldavtext import (ALARMS, alarm_lines, alert_minutes,
                              alert_word, calendar_body, ics_text,
                              read_component, unescape, unfold, when)

ROOM = 'calendar'
DOES = ("the user's calendars and reminders: read them, add to them, change, "
        "complete and delete an entry")
SECRETS = ('CALENDAR_USER', 'CALENDAR_PASSWORD')
PING = '/'

DAV = "{DAV:}"
CAL = "{urn:ietf:params:xml:ns:caldav}"
XML_HEAD = '<?xml version="1.0" encoding="utf-8"?>'
NAMESPACES = 'xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"'
LIST_BODY = (XML_HEAD + '<D:propfind %s><D:prop><D:displayname/>'
             '<D:resourcetype/><C:supported-calendar-component-set/>'
             '</D:prop></D:propfind>' % NAMESPACES)
SLUG = re.compile(r"[A-Za-z0-9._-]{1,120}")
ITEM = re.compile(r"[^./\\\x00-\x1f\x7f-\x9f][^/\\\x00-\x1f\x7f-\x9f]{0,254}")
ETAG = re.compile(r'(?:W/)?"[\x21\x23-\x7e]{1,200}"')
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
TIMED = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
SHOWN = 100
MAX_DAYS = 366
ALERT_FORM = ("how long before the start a CalDAV client alerts: a number and m, h "
              "or d (\"15m\", \"2h\", \"1d\"; at most 28d)")


def _client(app):
    return app.client(ROOM, lambda: clientmod.Client(
        app, ROOM, clientmod.Basic("CALENDAR_USER", "CALENDAR_PASSWORD")))


def _home(client):
    return "/" + urllib.parse.quote(client.secret("CALENDAR_USER"), safe="") + "/"


def _dav(app, method, path, body, headers, ok):
    """One WebDAV request with the login; (client, answer) when the status
    is in `ok`, else a refusal."""
    client = _client(app)
    sent = dict(headers)
    client.auth.apply(client, sent)
    answer = client.raw(method, path, headers=sent, body=body.encode("utf-8"))
    if answer.status == 401:
        raise client.auth.wrong(client)
    if answer.status not in ok:
        raise Refused("room_refused", "The calendar room answered HTTP %d to "
                      "that." % answer.status, 502)
    return client, answer


def _xml(answer):
    try:
        return ET.fromstring(answer.body)
    except ET.ParseError:
        raise clientmod.refusal("bad_answer", ROOM) from None


def _props(response):
    """The <prop> of a response's propstat with status 200 (or None)."""
    for propstat in response.findall(DAV + "propstat"):
        status = propstat.findtext(DAV + "status") or ""
        if " 200 " in status + " ":
            return propstat.find(DAV + "prop")
    return None


def _text(props, name, cap):
    if name not in props:
        return None
    return shape.clean(unescape(props[name][1]), cap)


def _event(props):
    start_params, start_value = props.get("DTSTART", ({}, ""))
    start = when(start_value)
    all_day = start_params.get("VALUE") == "DATE" or len(start_value.strip()) == 8
    end = when(props.get("DTEND", ({}, ""))[1])
    if all_day and end and start and DAY.fullmatch(end) and end > start:
        last = datetime.date.fromisoformat(end) - datetime.timedelta(days=1)
        end = last.isoformat()
    row = {"title": _text(props, "SUMMARY", 200), "start": start, "end": end,
           "all_day": all_day, "place": _text(props, "LOCATION", 200),
           "repeats": "RRULE" in props, "alerts": props.get(ALARMS)}
    return {key: value for key, value in row.items() if value is not None}


def _reminder(props):
    status = props.get("STATUS", ({}, ""))[1].strip().upper()
    row = {"title": _text(props, "SUMMARY", 200),
           "due": when(props.get("DUE", ({}, ""))[1]),
           "done": status == "COMPLETED" or "COMPLETED" in props}
    return {key: value for key, value in row.items() if value is not None}


# ---- arguments and what is written --------------------------------------

def _stamp(app):
    moment = datetime.datetime.fromtimestamp(app.clock(), datetime.timezone.utc)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def _day(ctx, name, value):
    if DAY.fullmatch(value):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            pass
    raise _bad(ctx, name, "a day as YYYY-MM-DD")


def _bad(ctx, name, what):
    return Refused("bad_args", "“%s” of %s must be %s; see `butler help %s`."
                   % (name, ctx.op.name, what, ctx.op.name))


def _moment(ctx, name, required):
    """A day (date) or a day and time (datetime) given as text."""
    value = ctx.args.text(name, 16, required=required).strip()
    if not value:
        return None
    if DAY.fullmatch(value):
        return _day(ctx, name, value)
    if TIMED.fullmatch(value):
        try:
            return datetime.datetime.fromisoformat(value)
        except ValueError:
            pass
    raise _bad(ctx, name, "YYYY-MM-DD or YYYY-MM-DDTHH:MM")


def _ics_moment(prop, value):
    if isinstance(value, datetime.datetime):
        return "%s:%s" % (prop, value.strftime("%Y%m%dT%H%M%S"))
    return "%s;VALUE=DATE:%s" % (prop, value.strftime("%Y%m%d"))


def _shown(value):
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%dT%H:%M")
    return value.isoformat()


def _note(ctx, name, cap):
    """A free text where line breaks are allowed ("" when left out)."""
    value = ctx.args.raw(name)
    if value is None:
        return ""
    if (not isinstance(value, str) or len(value) > cap
            or any((ord(c) < 32 and c not in "\n") or 127 <= ord(c) < 160
                   for c in value)):
        raise _bad(ctx, name, "a text of at most %d characters (line breaks "
                   "allowed)" % cap)
    return value


def _slug(ctx):
    value = ctx.args.text("calendar", 120)
    if not SLUG.fullmatch(value) or value in (".", ".."):
        raise _bad(ctx, "calendar", "a calendar's name as calendar.list "
                   "gives it")
    return value


def _not_there():
    return Refused("unknown", "There is no such calendar, or it holds the "
                   "other kind (events or reminders); `butler calendar.list` "
                   "shows them.", 404)


def _holds(prop):
    """"events", "reminders" or "both" from a collection's properties."""
    comps = {(comp.get("name") or "").upper() for comp in prop.iter(CAL + "comp")}
    has_events, has_todos = "VEVENT" in comps, "VTODO" in comps
    return ("both" if has_events == has_todos
            else "events" if has_events else "reminders")


def _takes(app, calendar, kind):
    """Refuse (_not_there) unless the calendar exists and holds this kind:
    the room itself would store an event in a reminder list."""
    client = _client(app)
    _, answer = _dav(app, "PROPFIND", _home(client) + calendar + "/", LIST_BODY, {
        "Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
        (207, 404))
    prop = None
    if answer.status == 207:
        for response in _xml(answer).findall(DAV + "response"):
            prop = _props(response)
            break
    kinds = prop.find(DAV + "resourcetype") if prop is not None else None
    wanted = "events" if kind == "VEVENT" else "reminders"
    if (kinds is None or kinds.find(CAL + "calendar") is None
            or _holds(prop) not in (wanted, "both")):
        raise _not_there()


def _put(ctx, calendar, kind, lines):
    app = ctx.app
    _takes(app, calendar, kind)
    uid = secrets.token_hex(16) + "@spielhaus"
    client = _client(app)
    path = _home(client) + calendar + "/" + uid + ".ics"
    body = calendar_body(["BEGIN:" + kind, "UID:" + uid, "DTSTAMP:" + _stamp(app)]
                         + lines + ["END:" + kind])
    _, answer = _dav(app, "PUT", path, body, {
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"},
        (200, 201, 204, 404, 405, 409))
    if answer.status in (404, 405, 409):
        raise _not_there()


# ---- the errands ---------------------------------------------------------

def _list(ctx):
    client = _client(ctx.app)
    home = _home(client)
    _, answer = _dav(ctx.app, "PROPFIND", home, LIST_BODY, {
        "Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        (207, 404))
    if answer.status == 404:
        return {"calendars": []}
    rows = []
    for response in _xml(answer).findall(DAV + "response"):
        prop = _props(response)
        kinds = prop.find(DAV + "resourcetype") if prop is not None else None
        if kinds is None or kinds.find(CAL + "calendar") is None:
            continue
        href = urllib.parse.unquote(response.findtext(DAV + "href") or "")
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        row = {"calendar": shape.clean(slug, 120),
               "name": shape.clean(prop.findtext(DAV + "displayname"), 120),
               "holds": _holds(prop)}
        rows.append({key: value for key, value in row.items() if value})
    return {"calendars": rows}


def _mark(user, response, prop):
    """What a later errand needs to name one item again: its calendar, its
    file name there and its ETag. None unless the room's answer gives all
    three in a form that is safe to send back: such a row gets no handle
    and can only be changed in a CalDAV client."""
    href = (response.findtext(DAV + "href") or "").split("?", 1)[0]
    parts = [urllib.parse.unquote(part) for part in href.split("/")]
    etag = (prop.findtext(DAV + "getetag") or "").strip()
    if (len(parts) < 3 or parts[-3] != user or not SLUG.fullmatch(parts[-2])
            or not ITEM.fullmatch(parts[-1]) or not ETAG.fullmatch(etag)):
        return None
    return {"calendar": parts[-2], "name": parts[-1], "etag": etag}


def _rows(app, name, kind, pairs):
    """The answer of a listing: the rows of `pairs` [(row, mark)], each
    shown row with a mark under a handle ("entry") for calendar.change,
    calendar.done and calendar.delete."""
    rows = []
    for number, (row, mark) in enumerate(pairs):
        if mark is not None and number < SHOWN:
            row = dict({"entry": app.handles.put(ROOM, dict(mark, kind=kind))},
                       **row)
        rows.append(row)
    out = shape.listing(name, rows, SHOWN)
    out["count"] = len(rows)
    return out


def _report(ctx, calendar, comp, extra=""):
    """[(the component's fields, its mark or None)] of a calendar's items."""
    body = (XML_HEAD + '<C:calendar-query %s><D:prop><D:getetag/>'
            '<C:calendar-data/>'
            '</D:prop><C:filter><C:comp-filter name="VCALENDAR">'
            '<C:comp-filter name="%s">%s</C:comp-filter></C:comp-filter>'
            '</C:filter></C:calendar-query>' % (NAMESPACES, comp, extra))
    client = _client(ctx.app)
    _, answer = _dav(ctx.app, "REPORT", _home(client) + calendar + "/", body,
                     {"Depth": "1",
                      "Content-Type": "application/xml; charset=utf-8"},
                     (207, 404))
    if answer.status == 404:
        raise _not_there()
    found, user = [], client.secret("CALENDAR_USER")
    for response in _xml(answer).findall(DAV + "response"):
        prop = _props(response)
        data = prop.findtext(CAL + "calendar-data") if prop is not None else None
        props = read_component(data or "", comp)
        if props is not None:
            mark = _mark(user, response, prop)
            found.append((props, mark if mark and mark["calendar"] == calendar
                          else None))
    return found


def _events(ctx):
    calendar = _slug(ctx)
    first = _day(ctx, "from", ctx.args.text("from", 10))
    last = _day(ctx, "to", ctx.args.text("to", 10))
    if last < first or (last - first).days > MAX_DAYS:
        raise _bad(ctx, "to", "a day not before “from” and at most %d days "
                   "after it" % MAX_DAYS)
    window = '<C:time-range start="%s" end="%s"/>' % (
        escape(first.strftime("%Y%m%dT000000Z")),
        escape(last.strftime("%Y%m%dT235959Z")))
    pairs = [(_event(props), mark)
             for props, mark in _report(ctx, calendar, "VEVENT", window)]
    pairs.sort(key=lambda pair: pair[0].get("start") or "")
    return _rows(ctx.app, "events", "VEVENT", pairs)


def _reminders(ctx):
    calendar = _slug(ctx)
    only_open = ctx.args.flag("open", True)
    first = last = None
    if ctx.args.has("from") or ctx.args.has("to"):
        first = _day(ctx, "from", ctx.args.text("from", 10)).isoformat()
        last = _day(ctx, "to", ctx.args.text("to", 10)).isoformat()
        if last < first:
            raise _bad(ctx, "to", "a day not before “from”")
    pairs = []
    for props, mark in _report(ctx, calendar, "VTODO"):
        row = _reminder(props)
        # with two days named: only the reminders due between them, both
        # included; one without a day is left out then
        if first is not None and not first <= (row.get("due") or "")[:10] <= last:
            continue
        if not (row["done"] and only_open):
            pairs.append((row, mark))
    pairs.sort(key=lambda pair: (pair[0].get("due") is None,
                                 pair[0].get("due") or ""))
    return _rows(ctx.app, "reminders", "VTODO", pairs)


def _texts(ctx):
    title = ctx.args.text("title", 200).strip()
    place = ctx.args.text("place", 200, required=False).strip()
    note = _note(ctx, "note", 2000).strip()
    return title, place, note


def _add(ctx):
    calendar = _slug(ctx)
    title, place, note = _texts(ctx)
    start = _moment(ctx, "start", True)
    end = _moment(ctx, "end", False)
    timed = isinstance(start, datetime.datetime)
    if end is None:
        end = start + datetime.timedelta(hours=1) if timed else start
    elif isinstance(end, datetime.datetime) != timed or end < start:
        raise _bad(ctx, "end", "of the same form as “start” and not before it")
    alert = ctx.args.text("alert", 8, required=False).strip()
    minutes = alert_minutes(alert) if alert else None
    if alert and minutes is None:
        raise _bad(ctx, "alert", ALERT_FORM)
    stop = end if timed else end + datetime.timedelta(days=1)
    lines = [_ics_moment("DTSTART", start), _ics_moment("DTEND", stop),
             "SUMMARY:" + ics_text(title)]
    if place:
        lines.append("LOCATION:" + ics_text(place))
    if note:
        lines.append("DESCRIPTION:" + ics_text(note))
    if alert:                           # an alarm inside the entry: it moves and goes with it
        lines += alarm_lines(minutes)
    _put(ctx, calendar, "VEVENT", lines)
    out = {"added": True, "calendar": calendar, "title": title,
           "start": _shown(start), "end": _shown(end)}
    if alert:
        out["alert"] = alert_word(minutes)
    return out


def _remind(ctx):
    calendar = _slug(ctx)
    title = ctx.args.text("title", 200).strip()
    note = _note(ctx, "note", 2000).strip()
    due = _moment(ctx, "due", False)
    lines = ["SUMMARY:" + ics_text(title), "STATUS:NEEDS-ACTION"]
    if due is not None:
        lines.append(_ics_moment("DUE", due))
    if note:
        lines.append("DESCRIPTION:" + ics_text(note))
    _put(ctx, calendar, "VTODO", lines)
    out = {"added": True, "calendar": calendar, "title": title}
    if due is not None:
        out["due"] = _shown(due)
    return out


OPS = [
    Op("calendar.list", _list, "",
       "The user's calendars and reminder lists.",
       details=("Rows: calendar (the name the other calendar errands take), "
                "name (as a CalDAV client shows it), holds (events, reminders or "
                "both).",)),
    Op("calendar.events", _events,
       '\'{"calendar": "personal", "from": "2030-05-20", "to": "2030-05-27"}\'',
       "The entries of one calendar between two days, by start.",
       details=("calendar: from calendar.list.",
                "from, to: days as YYYY-MM-DD, both included, at most 366 "
                "days apart.",
                "Rows: entry (a handle for calendar.change and "
                "calendar.delete, good for half an hour), title, start, end "
                "(for an all-day entry the last day), all_day, place, "
                "repeats (a repeating entry shows its first date), alerts "
                "(how long before the start a CalDAV client alerts: \"15m\", "
                "\"1d\"; \"other\" for an alert of another kind). Up to "
                "100; count is how many matched."),
       keys=("calendar", "from", "to")),
    Op("calendar.reminders", _reminders, '\'{"calendar": "tasks"}\'',
       "The reminders of one reminder list, all of them or those due "
       "between two days.",
       details=("calendar: from calendar.list (one that holds reminders).",
                "open: false also shows the done ones (true when left out).",
                "from, to: days as YYYY-MM-DD, both included and given "
                "together: only the reminders due between them (one "
                "without a day is left out then). Left out, the whole list.",
                "Rows: entry (a handle for calendar.done, calendar.change "
                "and calendar.delete), title, due, done. Up to 100."),
       keys=("calendar", "open", "from", "to")),
    Op("calendar.add", _add,
       '\'{"calendar": "personal", "title": "Dinner", '
       '"start": "2030-05-20T19:30"}\'',
       "Add an entry to a calendar; it shows in the user's CalDAV clients within minutes. "
       "It never replaces or changes an entry (calendar.change does).",
       details=("start: YYYY-MM-DD for an all-day entry, YYYY-MM-DDTHH:MM "
                "for a timed one (local time wherever the user's device is).",
                "end: the same form, not before start (left out: the same "
                "day, or one hour later).",
                "title: up to 200 characters; place: up to 200; note: up "
                "to 2000, line breaks allowed.",
                "alert: " + ALERT_FORM + ". It is part of the entry: it "
                "moves with it and goes with it. For \"remind me the day "
                "before\" of an appointment this is the way; of an all-day "
                "entry the start is its midnight. A reminder "
                "(calendar.remind) is a task of its own in a reminder list."),
       keys=("calendar", "title", "start", "end", "place", "note", "alert")),
    Op("calendar.remind", _remind,
       '\'{"calendar": "tasks", "title": "Call back", "due": "2030-05-21"}\'',
       "Add a reminder to a reminder list.",
       details=("due: YYYY-MM-DD or YYYY-MM-DDTHH:MM (local time); left out "
                "for none.",
                "title: up to 200 characters; note: up to 2000."),
       keys=("calendar", "title", "due", "note")),
]
