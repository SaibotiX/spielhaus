# rooms/hub2/app/ai/ops_cal.py — the calendar ops of the AI link (hub
# sessions only): the calendars (listed, a new one made, one renamed,
# recoloured, hidden or shown), the entries of a range, the search, an
# entry added, changed or removed, and a CSV or iCalendar file imported.
# Times are the hub's local wall time: "YYYY-MM-DDTHH:MM" for a timed
# entry, "YYYY-MM-DD" for an all-day one (its end is its last day). A
# timed entry without an end lasts an hour; changing only the start of an
# entry keeps its length. Repeat rules are cal/rules.py's normal form.
# No op here deletes a calendar or reorders them.

import datetime

from cal import api as calapi
from cal import calendars as calmod
from cal import calio, entries, occur

from ai.opkit import Op, Refused

TEXT_CAP = {"title": 200, "place": 200, "notes": 2000}
RANGE_DAYS = 400
HOUR = datetime.timedelta(hours=1)
ENTRY_KEYS = ("title", "start", "end", "all_day", "calendar", "place",
              "notes", "rule", "until")


def _today(app):
    return app.wall_clock().astimezone(app.tz).date()


def _wall(value, all_day):
    if value is None:
        return None
    return entries.stored(value) if all_day else \
        value.strftime("%Y-%m-%dT%H:%M")


def _invalid(error):
    return Refused("invalid", error.sentence)


def _calendar(ctx, default):
    name = ctx.args.text("calendar", 80, required=False)
    if not name:
        return default
    row = calmod.find(ctx.app.db, name)
    if row is None:
        raise Refused("unknown_calendar", "There is no calendar of that "
                      "name; cal.calendars lists them.")
    return row["slug"]


def _when(ctx, name, all_day, required=True):
    value = ctx.args.text(name, 40, required=required, default=None)
    if value is None:
        return None
    try:
        return calapi.parse_when(value, all_day)
    except ValueError:
        raise Refused("bad_args", "Give “%s” as %s." % (
            name, "YYYY-MM-DD" if all_day else "YYYY-MM-DDTHH:MM")) from None


def _texts(ctx, defaults):
    return {name: ctx.args.text(name, cap, required=False,
                                default=defaults.get(name, ""))
            for name, cap in TEXT_CAP.items()}


def _rule(ctx, default):
    if not ctx.args.has("rule"):
        return default
    value = ctx.args.raw("rule")
    if value is not None and not isinstance(value, dict):
        raise Refused("bad_args", "Give “rule” as an object like {\"freq\": "
                      "\"weekly\", \"weekdays\": [0]}, or null for none.")
    return value


def _until(ctx, default):
    if not ctx.args.has("until"):
        return default
    value = ctx.args.raw("until")
    if value is None:
        return None
    if not isinstance(value, str):
        raise Refused("bad_args", "Give “until” as YYYY-MM-DD.")
    try:
        return datetime.date.fromisoformat(value[:10])
    except ValueError:
        raise Refused("bad_args", "Give “until” as YYYY-MM-DD.") from None


def _occ(occ):
    return {"uid": occ["uid"], "day": occ["day"].isoformat(),
            "calendar": occ["calendar"], "title": occ["title"],
            "place": occ["place"], "notes": occ["notes"],
            "all_day": bool(occ["all_day"]),
            "start": _wall(occ["start"], occ["all_day"]),
            "end": _wall(occ["end"], occ["all_day"]),
            "repeating": bool(occ["repeating"]),
            "changed": bool(occ["changed"])}


def calendars(ctx):
    return {"calendars": entries.calendars(ctx.app),
            "default": entries.default_calendar(ctx.app)}


def _calendar_invalid(error):
    return Refused("invalid", error.sentence())


def calendar_add(ctx):
    name = ctx.args.text("name", calmod.NAME_MAX)
    colour = ctx.args.text("colour", 7, required=False,
                           default=calmod.DEFAULT_COLOUR)
    try:
        slug = calmod.create(ctx.app.db, name, colour, ctx.app.wall_clock())
    except calmod.Invalid as error:
        raise _calendar_invalid(error) from None
    return {"calendar": slug}


def calendar_update(ctx):
    name = ctx.args.text("calendar", 80)
    row = calmod.find(ctx.app.db, name)
    if row is None:
        raise Refused("unknown_calendar", "There is no calendar of that "
                      "name; cal.calendars lists them.")
    new_name = ctx.args.text("name", calmod.NAME_MAX, required=False,
                             default=row["name"])
    colour = ctx.args.text("colour", 7, required=False,
                           default=row["colour"])
    hidden = ctx.args.flag("hidden", None)
    if (new_name, colour) != (row["name"], row["colour"]):
        try:
            calmod.edit(ctx.app.db, row["slug"], new_name, colour)
        except calmod.Invalid as error:
            raise _calendar_invalid(error) from None
    if hidden is not None:
        calmod.set_hidden(ctx.app.db, row["slug"], hidden)
    return {"calendar": row["slug"]}


def listing(ctx):
    first = _when(ctx, "from", True)
    last = _when(ctx, "to", True)
    if last < first or (last - first).days > RANGE_DAYS:
        raise Refused("bad_args", "“to” must be on or after “from”, at "
                      "most 400 days later.")
    found = occur.between(ctx.app, first, last, include_hidden=True)
    return {"entries": [_occ(occ) for occ in found]}


def search(ctx):
    query = ctx.args.text("q", 200)
    found = occur.search(ctx.app, query, _today(ctx.app))
    out = []
    for event, nxt in found:
        all_day = bool(event["all_day"])
        out.append({"uid": event["uid"], "title": event["title"],
                    "calendar": event["calendar"], "place": event["place"],
                    "notes": event["notes"], "all_day": all_day,
                    "start": _wall(event["start_value"], all_day),
                    "end": _wall(event["end_value"], all_day),
                    "rule": event["rule_value"],
                    "until": event["until"],
                    "next": _occ(nxt) if nxt else None})
    return {"entries": out}


def add(ctx):
    app = ctx.app
    all_day = ctx.args.flag("all_day")
    start = _when(ctx, "start", all_day)
    end = _when(ctx, "end", all_day, required=False)
    if end is None:
        end = start if all_day else start + HOUR
    try:
        uid, _created = entries.create(
            app, calendar=_calendar(ctx, entries.default_calendar(app)),
            start=start, end=end, all_day=all_day, rule=_rule(ctx, None),
            until=_until(ctx, None), source="api", **_texts(ctx, {}))
    except entries.Invalid as error:
        raise _invalid(error) from None
    return {"uid": uid}


def _event(ctx):
    uid = ctx.args.text("uid", entries.UID_MAX)
    event = entries.get(ctx.app, uid)
    if event is None:
        raise Refused("unknown_entry", "There is no entry with that uid.",
                      404)
    return uid, event


def update(ctx):
    uid, event = _event(ctx)
    was_all_day = bool(event["all_day"])
    all_day = ctx.args.flag("all_day", was_all_day)
    start = _when(ctx, "start", all_day, required=False)
    end = _when(ctx, "end", all_day, required=False)
    if all_day != was_all_day and start is None:
        if all_day:
            start = event["start_value"].date()
        else:
            raise Refused("bad_args", "Give “start” (and “end”) when an "
                          "all-day entry gets a time.")
    if start is None:
        start = event["start_value"]
    if end is None:
        if ctx.args.has("start") or all_day != was_all_day:
            length = event["end_value"] - event["start_value"]
            end = start + (length if all_day == was_all_day else
                           (HOUR if not all_day else datetime.timedelta()))
        else:
            end = event["end_value"]
    rule = _rule(ctx, event["rule_value"])
    until = _until(ctx, None if ctx.args.has("rule")
                   else event["until_value"])
    defaults = {name: event[name] for name in TEXT_CAP}
    try:
        values = entries.check(
            ctx.app, calendar=_calendar(ctx, event["calendar"]),
            start=start, end=end, all_day=all_day, rule=rule, until=until,
            **_texts(ctx, defaults))
    except entries.Invalid as error:
        raise _invalid(error) from None
    entries.update(ctx.app, uid, values, keep_exceptions=True)
    return {"uid": uid}


def remove(ctx):
    uid, _event_row = _event(ctx)
    return {"removed": entries.delete(ctx.app, uid)}


def import_file(ctx):
    app = ctx.app
    name = ctx.args.text("name", 200)
    slug = _calendar(ctx, entries.default_calendar(app))
    data, size = [], 0
    for chunk in ctx.chunks or ():
        size += len(chunk)
        if size > calio.CAP_IMPORT:
            raise Refused("too_large", "A calendar file may be at most "
                          "8 MB.", 413)
        data.append(chunk)
    try:
        counts, refused = calio.run_import(app, b"".join(data), name, slug)
    except ValueError as error:
        raise Refused("invalid", str(error)) from None
    return dict(counts, problems=[
        {"line": line, "sentence": sentence}
        for line, sentence in sorted(refused)[:calio.REFUSED_SHOWN]])


_TIMES = ("Times are local: \"YYYY-MM-DDTHH:MM\" for a timed entry, "
          "\"YYYY-MM-DD\" with \"all_day\": true for a whole day (its "
          "\"end\" is the last day).")
_RULE = ("A repeat: \"rule\": {\"freq\": \"daily\"|\"weekly\"|\"monthly\"|"
         "\"yearly\", \"interval\": 1..99, \"weekdays\": [0..6] (weekly "
         "only, 0 = Monday), \"count\": 1..1000}; or \"until\": "
         "\"YYYY-MM-DD\" (inclusive) instead of a count.")

OPS = [
    Op("cal.calendars", calendars, "",
       "The calendars (slug, name, colour, hidden) and the default one."),
    Op("cal.calendar_add", calendar_add, '\'{"name": "Deadlines", "colour": '
       '"#d32f2f"}\'',
       "A new calendar; answers its slug.", keys=("name", "colour"),
       details=["\"name\" is 1 to 60 characters and not taken; \"colour\" "
                "is #rgb or #rrggbb (default grey). An entry has no colour "
                "of its own: it shows its calendar's colour, so to colour "
                "entries move them (cal.update with \"calendar\") into a "
                "calendar of that colour."]),
    Op("cal.calendar_update", calendar_update, '\'{"calendar": "deadlines", '
       '"colour": "#b71c1c"}\'',
       "Rename, recolour, hide or show a calendar (only the keys you "
       "give); its entries stay.",
       keys=("calendar", "name", "colour", "hidden"),
       details=["\"calendar\" is a slug or a name; the slug never changes. "
                "\"hidden\": true takes it out of the user's views, false "
                "shows it again. Say what you changed: every entry of the "
                "calendar changes its look."]),
    Op("cal.list", listing, '\'{"from": "2030-05-20", "to": "2030-05-26"}\'',
       "Every entry overlapping the days from..to (at most 400 days), "
       "repeats expanded, hidden calendars included.", keys=("from", "to"),
       details=[_TIMES]),
    Op("cal.search", search, '\'{"q": "dentist"}\'',
       "Entries whose title, place or notes hold the words, with the next "
       "date of each.", keys=("q",)),
    Op("cal.add", add, '\'{"title": "Dentist", "start": '
       '"2030-05-24T09:30", "end": "2030-05-24T10:15"}\'',
       "A new entry or a repeating series; answers its uid.",
       keys=ENTRY_KEYS,
       details=[_TIMES, "Without \"end\" a timed entry lasts an hour. "
                "\"calendar\" is a slug or a name (default: the user's "
                "default calendar); \"place\" and \"notes\" are optional.",
                _RULE],
       example='hub cal.add \'{"title": "Team meeting", "start": '
               '"2030-05-21T14:00", "end": "2030-05-21T15:00", "rule": '
               '{"freq": "weekly", "weekdays": [1]}, "until": '
               '"2030-08-13"}\''),
    Op("cal.update", update, '\'{"uid": "hub-…", "start": '
       '"2030-05-25T09:30"}\'',
       "Change the named fields of an entry (a series as a whole); "
       "changing only the start keeps its length.",
       keys=("uid",) + ENTRY_KEYS,
       details=[_TIMES, "\"rule\": null ends the repeating.", _RULE]),
    Op("cal.remove", remove, '\'{"uid": "hub-…"}\'',
       "Remove one entry (a series as a whole). Ask the user first.",
       keys=("uid",)),
    Op("cal.import", import_file, '\'{"name": "plan.ics", "calendar": '
       '"work"}\'',
       "Import a CSV or iCalendar file into a calendar; entries already "
       "there are not added twice.", mode="upload", keys=("name",
                                                         "calendar"),
       example="hub cal.import '{\"name\": \"plan.ics\"}' --file plan.ics"),
]
