# rooms/butler/app/rooms/caldavcare.py — the care errands of the calendar
# room (Radicale): change an entry or a reminder, complete a reminder,
# delete an entry. What the user can do in a CalDAV client.
#
# A calendar entry is the user's own data, other devices sync with the
# same server, and the house has no backup. So three things hold for every
# errand here. (1) An entry is named only by the handle a listing gave
# (calendar.events, calendar.reminders); behind it are the entry's file
# name and its ETag, and the path that goes out is built from the house's
# user, the checked calendar name and that one quoted file name: it always
# names one item and can never name a calendar. (2) Every write carries
# If-Match with the ETag of the version that was listed, and the entry is
# read again first: when another device changed or removed it meanwhile, the
# room answers 412 (or the ETags differ) and nothing is written; the
# answer says to list it anew. (3) A change edits the entry's own text
# line by line (rooms/caldavtext.py), so repetition, guests, a client's
# own fields and, unless an "alert" is asked for, alarms go back untouched.
#
# Changing and deleting take the second look of core/sure.py. Completing
# a reminder does not: "undo": true opens it again. Only PUT and DELETE
# on one item and GET of it are sent from here; no calendar is made,
# renamed, changed or removed.

import datetime
import threading
import urllib.parse

from core import handles, shape, sure, tally
from core.opkit import Op, Refused

from rooms import caldav, caldavtext

ROOM = caldav.ROOM
EVENT_FIELDS = ("title", "start", "end", "place", "note", "alert")
REMINDER_FIELDS = ("title", "due", "note")
FIELDS = ("title", "start", "end", "due", "place", "note", "alert")
FORMS = {"date": "a day as YYYY-MM-DD (it is an all-day entry)",
         "utc": "YYYY-MM-DDTHH:MMZ (this entry's times are UTC and end in Z, "
                "as the listing shows them)",
         "local": "YYYY-MM-DDTHH:MM without a Z (this entry's times are "
                  "local, as the listing shows them)"}
CHANGED = ("Another device changed this entry after it was "
           "listed, so nothing was done. List it anew with `butler "
           "calendar.%s` and decide with what it says now. (The butler "
           "counts this: the third time within an hour is the user's to "
           "look at.)")
OWN_CHANGE = ("The butler itself has changed this entry since that handle "
              "was listed (calendar.change or calendar.done, in this or "
              "another conversation), so nothing was done with the old "
              "handle. Use the \"entry\" handle that errand answered, or "
              "list the entry anew with `butler calendar.%s`.")
KEEPS_CHANGING = ("This entry has now changed under the butler %d times "
                  "within an hour: another device keeps writing it. Nothing "
                  "was done. Stop here and tell the user; do not list it "
                  "and try once more.")
CHANGED_MOST = 3
HOUR = 3600.0
GONE = ("This entry is no longer in the calendar (it was deleted on "
        "another device or by an earlier errand). Nothing was done.")


def _mark(ctx):
    """What stands behind the handle "entry": calendar, name, etag, kind."""
    mark = ctx.app.handles.get(ROOM, ctx.args.text("entry", 20))
    if (not isinstance(mark, dict) or mark.get("kind") not in ("VEVENT", "VTODO")
            or not all(isinstance(mark.get(key), str)
                       for key in ("calendar", "name", "etag"))):
        raise Refused("stale_handle", handles.STALE, 404)
    return mark


def _path(client, mark):
    """The path of the one item a mark names. Each piece is checked here
    again: the result ends in a file name, never in a slash."""
    if (not caldav.SLUG.fullmatch(mark["calendar"])
            or mark["calendar"] in (".", "..")
            or not caldav.ITEM.fullmatch(mark["name"])
            or not caldav.ETAG.fullmatch(mark["etag"])):
        raise Refused("stale_handle", handles.STALE, 404)
    return (caldav._home(client) + mark["calendar"] + "/"
            + urllib.parse.quote(mark["name"], safe=""))


def _listing(mark):
    return "events" if mark["kind"] == "VEVENT" else "reminders"


class _Met:
    """Which listed versions of each entry another device has replaced
    within the hour, and which ones the butler replaced itself (in
    memory)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.seen = {}                  # (calendar, name) -> {old etag: when}
        self.own = {}                   # (calendar, name, old etag) -> when


def _wrote(app, mark):
    """The butler itself has just written over the version `mark` names:
    a later errand with that old handle is told so, and another device is
    not blamed for it."""
    met, now = app.client("calendar-changed", _Met), app.clock()
    with met.lock:
        for key in [key for key, when in met.own.items() if now - when >= HOUR]:
            del met.own[key]
        met.own[(mark["calendar"], mark["name"], mark["etag"])] = now


def _changed(app, mark):
    """The refusal for an entry another device changed meanwhile. Each
    listed version that went stale is counted once per entry, so the
    advice to list it anew ends at the third within an hour."""
    met, now = app.client("calendar-changed", _Met), app.clock()
    key = (mark["calendar"], mark["name"])
    with met.lock:
        mine = met.own.get(key + (mark["etag"],))
        if mine is not None and now - mine < HOUR:
            return Refused("changed", OWN_CHANGE % _listing(mark), 409)
        for other in list(met.seen):
            met.seen[other] = {etag: when for etag, when in met.seen[other].items()
                               if now - when < HOUR}
            if not met.seen[other]:
                del met.seen[other]
        versions = met.seen.setdefault(key, {})
        versions.setdefault(mark["etag"], now)
        count = len(versions)
    if count >= CHANGED_MOST:
        return Refused("changed", KEEPS_CHANGING % count, 409)
    return Refused("changed", CHANGED % _listing(mark), 409)


def _client_only(why):
    return Refused("client_only", "The butler does not do this to this entry: "
                   "%s. The user changes it in a CalDAV client." % why, 409)


def _read(app, mark):
    """The entry as the room has it now; a refusal when it is gone, when
    it is no longer the version that was listed, or when its text cannot
    be changed safely."""
    client = caldav._client(app)
    _, answer = caldav._dav(app, "GET", _path(client, mark), "", {}, (200, 404))
    if answer.status == 404:
        raise Refused("gone", GONE, 404)
    if answer.headers.get("etag", "").strip() != mark["etag"]:
        raise _changed(app, mark)
    try:
        return caldavtext.Entry(answer.body.decode("utf-8"), mark["kind"])
    except ValueError:                  # also what a wrong byte raises
        raise _client_only("its text is not what the butler can read line by "
                     "line") from None


def _write(app, mark, entry):
    """Put the changed text back, only over the version that was listed.
    A fresh handle for the entry as it is now, None when the room does not
    name its new ETag."""
    client = caldav._client(app)
    _, answer = caldav._dav(app, "PUT", _path(client, mark), entry.text(), {
        "If-Match": mark["etag"],
        "Content-Type": "text/calendar; charset=utf-8"},
        (200, 201, 204, 404, 412))
    if answer.status == 404:
        raise Refused("gone", GONE, 404)
    if answer.status == 412:
        raise _changed(app, mark)
    _wrote(app, mark)                   # the listed version is the butler's own past now
    etag = answer.headers.get("etag", "").strip()
    if not caldav.ETAG.fullmatch(etag):
        return None
    return app.handles.put(ROOM, dict(mark, etag=etag))


def _answer(out, mark, fresh):
    """Add the entry's new handle to an answer, or say that there is none."""
    if fresh:
        out["entry"] = fresh
    else:
        out["note"] = ("For another change, list it anew (`butler "
                       "calendar.%s`): the old handle no longer fits."
                       % _listing(mark))
    return out


def _what(mark, entry, **more):
    """A "would" row: the entry as it stands now."""
    props = entry.props()
    title = caldav._text(props, "SUMMARY", 200) or "(no title)"
    repeats = ("RRULE" in props or "RDATE" in props or entry.parts > 1) or None
    if mark["kind"] == "VTODO":
        row = caldav._reminder(props)
        return sure.what("reminder", title, calendar=mark["calendar"],
                         due=row.get("due"), done=row["done"] or None,
                         repeats=repeats, **more)
    row = caldav._event(props)
    return sure.what("calendar entry", title, calendar=mark["calendar"],
                     start=row.get("start"), end=row.get("end"),
                     place=row.get("place"), repeats=repeats,
                     guests=entry.count("ATTENDEE") or None,
                     alerts=", ".join(entry.alerts()) or None, **more)


def _moment(ctx, name, kind=None):
    """The argument `name` as (a date or datetime, its form). With `kind`
    it must be of that form, the one the entry's own time has."""
    text = ctx.args.text(name, 17).strip()
    found = None
    try:
        if caldav.DAY.fullmatch(text):
            found = datetime.date.fromisoformat(text), "date"
        elif caldav.TIMED.fullmatch(text.rstrip("Z")) and text.count("Z") < 2:
            found = (datetime.datetime.fromisoformat(text.rstrip("Z")),
                     "utc" if text.endswith("Z") else "local")
    except ValueError:
        found = None
    if found is None or (kind is not None and found[1] != kind):
        raise caldav._bad(ctx, name, FORMS[kind] if kind else
                          "YYYY-MM-DD or YYYY-MM-DDTHH:MM")
    return found


def _shown(moment, kind, last_day=False):
    if kind == "date":
        return (moment - datetime.timedelta(days=1 if last_day else 0)).isoformat()
    return moment.strftime("%Y-%m-%dT%H:%M") + ("Z" if kind == "utc" else "")


def _words(ctx, entry, name, prop, cap, changes, lines=False, also=()):
    """Change one text of the entry (title, place, note). "" takes a place
    or a note away. `also` are lines that only repeat the old text in
    another form and go with it."""
    if lines:
        new = caldav._note(ctx, name, cap).strip()
    else:
        new = ctx.args.text(name, cap, required=(name == "title")).strip()
    props = entry.props()
    old = caldavtext.unescape(props[prop][1]) if prop in props else ""
    if new == old.strip():
        return
    if new:
        entry.set(prop, caldavtext.ics_text(new))
    else:
        entry.drop(prop)
    entry.drop(*also)
    if lines:
        changes.append("%s: %s" % (name, "replaced" if new and old.strip()
                                   else "added" if new else "removed"))
    else:
        changes.append("%s: %s -> %s" % (name, shape.clean(old, 80) or "(none)",
                                         shape.clean(new, 80) or "(none)"))


def _times(ctx, entry, changes):
    """Move an entry's start, its end or both, in the form its own times
    have. A new start alone keeps the length."""
    props = entry.props()
    if "RRULE" in props or "RDATE" in props or entry.parts > 1:
        raise _client_only("it repeats, and moving a repeating entry moves every "
                     "occurrence and breaks its exceptions")
    start = caldavtext.form(props["DTSTART"]) if "DTSTART" in props else None
    if start is None:
        raise _client_only("the butler cannot read when it starts")
    old_start, kind = start
    old_end = None
    if "DTEND" in props:
        end = caldavtext.form(props["DTEND"])
        if (end is None or end[1] != kind or props["DTEND"][0].get("TZID")
                != props["DTSTART"][0].get("TZID")):
            raise _client_only("its end is written in another form or time zone "
                         "than its start")
        old_end = end[0]
    new_start = _moment(ctx, "start", kind)[0] if ctx.args.has("start") else old_start
    new_end = old_end
    if ctx.args.has("end"):
        if "DURATION" in props:
            raise _client_only("it has a length instead of an end")
        new_end = _moment(ctx, "end", kind)[0]
        if new_end < new_start:
            raise caldav._bad(ctx, "end", "not before the entry's start")
        if kind == "date":              # written as the day after the last
            new_end += datetime.timedelta(days=1)
    elif old_end is not None:
        new_end = old_end + (new_start - old_start)
    if new_start != old_start:
        entry.set("DTSTART", caldavtext.stamp(new_start, kind))
        changes.append("start: %s -> %s" % (_shown(old_start, kind),
                                            _shown(new_start, kind)))
    if new_end != old_end:
        head = "DTEND" + entry.head("DTSTART")[len("DTSTART"):]
        entry.set("DTEND", caldavtext.stamp(new_end, kind), head=head)
        day = kind == "date"
        changes.append("end: %s -> %s" % (
            _shown(old_end, kind, day) if old_end is not None else "(none)",
            _shown(new_end, kind, day)))


def _due(ctx, entry, changes):
    """Move a reminder's day or time; "" takes it away."""
    props = entry.props()
    if "RRULE" in props:
        raise _client_only("it repeats, and its dates are the CalDAV client's to set")
    old = caldavtext.form(props["DUE"]) if "DUE" in props else None
    if "DUE" in props and old is None:
        raise _client_only("the butler cannot read when it is due")
    asked = ctx.args.raw("due")
    if isinstance(asked, str) and not asked.strip():
        if old is not None:
            entry.drop("DUE")
            changes.append("due: %s -> (none)" % _shown(*old))
        return
    new, kind = _moment(ctx, "due", old[1] if old else None)
    if old is not None and new == old[0]:
        return
    text = caldavtext.stamp(new, kind)
    if old is not None and props.get("DTSTART") == props["DUE"]:
        entry.set("DTSTART", text)      # the client wrote both alike
    entry.set("DUE", text, head="DUE;VALUE=DATE" if kind == "date" else "DUE")
    changes.append("due: %s -> %s" % (_shown(*old) if old else "(none)",
                                      _shown(new, kind)))


def _change(ctx):
    app = ctx.app
    mark = _mark(ctx)
    event = mark["kind"] == "VEVENT"
    allowed = EVENT_FIELDS if event else REMINDER_FIELDS
    given = [name for name in FIELDS if ctx.args.has(name)]
    for name in given:
        if name not in allowed:
            raise Refused("bad_args", "%s has no “%s”: calendar.change takes "
                          "%s for it; see `butler help calendar.change`."
                          % ("A calendar entry" if event else "A reminder",
                             name, ", ".join(allowed)))
    if not given:
        raise Refused("bad_args", "calendar.change needs at least one of %s; "
                      "see `butler help calendar.change`." % ", ".join(allowed))
    entry = _read(app, mark)
    before, changes = _what(mark, entry), []
    if "title" in given:
        _words(ctx, entry, "title", "SUMMARY", 200, changes)
    if "start" in given or "end" in given:
        _times(ctx, entry, changes)
    if "due" in given:
        _due(ctx, entry, changes)
    if "place" in given:
        _words(ctx, entry, "place", "LOCATION", 200, changes,
               also=("GEO", "X-APPLE-STRUCTURED-LOCATION"))
    if "note" in given:
        _words(ctx, entry, "note", "DESCRIPTION", 2000, changes, lines=True,
               also=("X-ALT-DESC",))
    if "alert" in given:                # one alert in place of those it has; "" takes them away
        asked = ctx.args.text("alert", 8, required=False).strip()
        minutes = caldavtext.alert_minutes(asked) if asked else None
        if asked and minutes is None:
            raise caldav._bad(ctx, "alert", caldav.ALERT_FORM)
        old, new = entry.alert(minutes)
        if old != new:
            changes.append("alert: %s -> %s" % (old or "(none)", new or "(none)"))
    if not changes:
        raise Refused("nothing", "The entry says all of that already; "
                      "nothing was changed.", 409)
    entry.touch(caldav._stamp(app), bump=any(
        line.startswith(("start", "end", "due")) for line in changes))
    before["changes"] = changes
    before["then"] = (
        "the entry is rewritten with these changes; CalDAV clients show them "
        "within minutes. Everything that is not named under \"changes\" "
        "(alarms, guests, a client's own fields) stays as it is"
        + ("; it repeats, so every occurrence changes" if before.get("repeats")
           else "")
        + ("; its guests are not told" if before.get("guests") else ""))

    def do():
        return _answer({"changed": changes}, mark, _write(app, mark, entry))

    asked = {name: ctx.args.raw(name) for name in given}
    target = "calendar:change:" + tally.fingerprint([
        mark["calendar"], mark["name"], mark["etag"], asked])
    return sure.confirm(ctx, target, [before], do)


def _delete(ctx):
    app = ctx.app
    mark = _mark(ctx)
    row = _what(mark, _read(app, mark))
    row["then"] = ("it is deleted from the calendar and leaves each CalDAV client at "
                   "its next sync"
                   + (", with every repetition" if row.get("repeats") else "")
                   + "; nothing brings it back")

    def do():
        client = caldav._client(app)
        _, answer = caldav._dav(app, "DELETE", _path(client, mark), "", {
            "If-Match": mark["etag"]}, (200, 204, 404, 412))
        if answer.status == 404:
            raise Refused("gone", GONE, 404)
        if answer.status == 412:
            raise _changed(app, mark)
        return {"deleted": True}

    target = "calendar:delete:" + tally.fingerprint([
        mark["calendar"], mark["name"], mark["etag"]])
    return sure.confirm(ctx, target, [row], do)


def _done(ctx):
    app = ctx.app
    mark = _mark(ctx)
    undo = ctx.args.flag("undo")
    if mark["kind"] != "VTODO":
        raise Refused("bad_args", "calendar.done takes a reminder: an "
                      "“entry” from `butler calendar.reminders`.")
    entry = _read(app, mark)
    props = entry.props()
    row = caldav._reminder(props)
    out = {"completed": not undo, "title": row.get("title")}
    if row["done"] != undo:
        out["did"] = ["nothing: the reminder is %s already"
                      % ("open" if undo else "done")]
        return {key: value for key, value in out.items() if value is not None}
    if "RRULE" in props:
        raise _client_only("it repeats: a CalDAV client sets its next date when it is "
                     "completed there")
    now = caldav._stamp(app)
    if undo:
        entry.set("STATUS", "NEEDS-ACTION")
        entry.drop("COMPLETED", "PERCENT-COMPLETE")
    else:
        entry.set("STATUS", "COMPLETED")
        entry.set("COMPLETED", now)
        entry.set("PERCENT-COMPLETE", "100")
    entry.touch(now, bump=True)
    out = _answer(out, mark, _write(app, mark, entry))
    return {key: value for key, value in out.items() if value is not None}


TWO_CALLS = ("The first call answers \"would\" (the entry as it stands, and "
             "for a change each field old -> new) and a \"confirm\" handle "
             "and writes nothing. Check it against what the user asked "
             "for, then run the same errand with \"confirm\" added. It "
             "cannot be undone: the house has no backup.")
MEANWHILE = ("The entry is only written over the version that was listed. "
             "When another device changed or removed it meanwhile, the errand "
             "refuses (changed, gone) and nothing is written: list it anew "
             "and decide with what it says now. At the third time within "
             "an hour the answer says to stop and tell the user. A handle "
             "from before the butler's own change is refused too, and the "
             "refusal says that it was the butler: the changing errand "
             "answered the handle to go on with.")
CODE = sure.limit_words("changes and deletions")

OPS = [
    Op("calendar.change", _change,
       '\'{"entry": "r-k3v9x2ab", "start": "2030-05-21T19:30"}\'',
       "Change a calendar entry or a reminder: its title, its time, its "
       "place, its note. Everything else in it stays. Two calls: the first "
       "only says what would change.",
       details=("entry: the handle of a row of calendar.events or "
                "calendar.reminders (good for half an hour).",
                "For a calendar entry: title, start, end, place, note, "
                "alert. For a reminder: title, due, note. Give only what "
                "changes; place, note, due or alert as \"\" takes it away.",
                "alert: as in calendar.add (\"1d\"): one alert that long "
                "before the start, in place of every alert the entry has.",
                "start, end, due: in the form the listing shows for this "
                "entry (a day, a local time, or a time ending in Z). A new "
                "start alone keeps the entry's length; end is the last day "
                "of an all-day entry.",
                "The time of a repeating entry is not changed here (title, "
                "place and note are, for every occurrence): the user does "
                "that in a CalDAV client.",
                TWO_CALLS, MEANWHILE, CODE),
       example='butler calendar.change \'{"entry": "r-k3v9x2ab", "start": '
               '"2030-05-21T19:30", "confirm": "c-7k2m9x4p"}\'',
       keys=("entry",) + FIELDS + sure.KEYS),
    Op("calendar.done", _done, '\'{"entry": "r-k3v9x2ab"}\'',
       "Mark a reminder as done; CalDAV clients show it completed within "
       "minutes.",
       details=("entry: the handle of a row of calendar.reminders.",
                "undo: true opens a done reminder again.",
                "The answer carries a new \"entry\" handle for the "
                "reminder as it is now. A repeating reminder is completed "
                "in a CalDAV client, which then sets its next date.",
                MEANWHILE),
       keys=("entry", "undo")),
    Op("calendar.delete", _delete, '\'{"entry": "r-k3v9x2ab"}\'',
       "Delete one calendar entry or reminder (a repeating one with every "
       "repetition). Two calls: the first only says what would go.",
       details=("entry: the handle of a row of calendar.events or "
                "calendar.reminders.",
                TWO_CALLS, MEANWHILE, CODE,
                "A whole calendar or reminder list is never deleted by the "
                "butler; a reminder that is done is better marked with "
                "calendar.done."),
       example='butler calendar.delete \'{"entry": "r-k3v9x2ab", "confirm": '
               '"c-7k2m9x4p"}\'',
       keys=("entry",) + sure.KEYS),
]
