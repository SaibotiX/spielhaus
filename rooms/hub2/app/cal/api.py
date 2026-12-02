# rooms/hub2/app/cal/api.py — the calendar for scripts (the API key):
#   GET    /hub/api/cal/entries?from=YYYY-MM-DD&to=YYYY-MM-DD
#          every occurrence in the range (at most 400 days), hidden
#          calendars included: {"entries": [{uid, day, calendar, title,
#          place, notes, all_day, start, end, start_utc, end_utc,
#          repeating, changed}]}; start and end are local wall time
#          ("YYYY-MM-DDTHH:MM", or dates with an inclusive end)
#   POST   /hub/api/cal/entries   JSON {title, start, end, all_day,
#          calendar (default: Settings'), place, notes, rule, until, uid}
#          -> 201 {uid, created} (200 with created false for a known uid);
#          a refusal is 400 {"error": "invalid", "field", "sentence"}
#   DELETE /hub/api/cal/entries/<uid>   -> {"deleted": true|false}
#   POST   /hub/api/cal/import?calendar=<slug>&name=<file name>  the file
#          as the body (CSV or iCalendar) -> {added, existing, refused,
#          problems: [{line, sentence}]}

import datetime
import urllib.parse

from core import timeutil, web

from cal import calendars, calio, entries, occur, prefs

MAX_RANGE_DAYS = 400
IMPORT_TYPES = ("text/csv", "text/calendar", "text/plain", web.OCTET_TYPE)


def _bad(sentence, field=None, status=400):
    body = {"error": "invalid", "sentence": sentence}
    if field:
        body["field"] = field
    return web.as_json(body, status)


def _date(text):
    try:
        return datetime.date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def _wall(value, all_day):
    return entries.stored(value) if all_day else value.strftime(
        "%Y-%m-%dT%H:%M")


def _utc(value, tz):
    if not isinstance(value, datetime.datetime):
        return None
    return timeutil.utc_text(timeutil.local_naive_to_utc(value, tz))


def list_entries(req):
    first, last = _date(req.arg("from")), _date(req.arg("to"))
    if first is None or last is None or last < first or \
            (last - first).days > MAX_RANGE_DAYS:
        return _bad("Give from and to as YYYY-MM-DD, at most 400 days "
                    "apart.")
    found = occur.between(req.app, first, last, include_hidden=True)
    return web.as_json({"entries": [{
        "uid": occ["uid"], "day": occ["day"].isoformat(),
        "calendar": occ["calendar"], "title": occ["title"],
        "place": occ["place"], "notes": occ["notes"],
        "all_day": occ["all_day"],
        "start": _wall(occ["start"], occ["all_day"]),
        "end": _wall(occ["end"], occ["all_day"]),
        "start_utc": _utc(occ["start"], req.app.tz),
        "end_utc": _utc(occ["end"], req.app.tz),
        "repeating": occ["repeating"], "changed": occ["changed"]}
        for occ in found]})


def parse_when(text, all_day):
    """A date (whole day) or a naive local / aware datetime from ISO
    text; ValueError otherwise."""
    if not isinstance(text, str):
        raise ValueError("not a time")
    text = text.strip()
    if all_day:
        return datetime.date.fromisoformat(text[:10])
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(text)


def create_entry(req):
    app = req.app
    body = req.json()
    if not isinstance(body, dict):
        return _bad("Send one JSON object.")
    all_day = body.get("all_day") is True
    try:
        start = parse_when(body.get("start"), all_day)
        end = parse_when(body.get("end", body.get("start")), all_day)
    except ValueError:
        return _bad("Give start and end as YYYY-MM-DD (all_day) or "
                    "YYYY-MM-DDTHH:MM.", "start")
    calendar = body.get("calendar") or prefs.default_calendar(app)
    row = calendars.find(app.db, calendar) if isinstance(calendar, str) \
        else None
    if row is None:
        return _bad("Choose a calendar that exists.", "calendar")
    uid = body.get("uid")
    texts = {name: body.get(name) or "" for name in ("title", "place",
                                                      "notes")}
    if any(not isinstance(value, str) for value in texts.values()) or \
            (uid is not None and not isinstance(uid, str)):
        return _bad("Title, place, notes and uid are texts.")
    try:
        uid, created = entries.create(
            app, calendar=row["slug"], start=start, end=end, all_day=all_day,
            rule=body.get("rule"), until=body.get("until"), source="api",
            uid=uid, **texts)
    except entries.Invalid as error:
        return _bad(error.sentence, error.field)
    return web.as_json({"uid": uid, "created": created},
                       201 if created else 200)


def delete_entry(req):
    try:
        uid = urllib.parse.unquote(req.params["uid"], errors="strict")
    except UnicodeDecodeError:
        raise web.HttpError(404) from None
    return web.as_json({"deleted": entries.delete(req.app, uid)})


def import_file(req):
    app = req.app
    slug = req.arg("calendar")
    row = calendars.find(app.db, slug) if slug else None
    if slug and row is None:
        return _bad("Choose a calendar that exists.", "calendar")
    try:
        counts, refused = calio.run_import(
            app, req.body or b"", req.arg("name"),
            row["slug"] if row else prefs.default_calendar(app))
    except ValueError as error:
        return _bad(str(error), "file")
    return web.as_json(dict(counts, problems=[
        {"line": line, "sentence": sentence}
        for line, sentence in sorted(refused)[:calio.REFUSED_SHOWN]]))
