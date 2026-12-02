# rooms/hub2/app/cal/weektab.py — the Week's routes:
#   GET  /hub/week[?d=YYYY-MM-DD][&all=1]       the Week
#   GET  /hub/week/new[?d=&t=&end=&back=]       the add page, prefilled
#   POST /hub/week/entries                      a new entry
#   GET  /hub/week/entries/<uid>[?d=]           an entry's page (d: the
#                                               date of a series)
#   POST /hub/week/entries/<uid>/edit           its changes (scope: one,
#                                               following or all)
#   POST /hub/week/entries/<uid>/delete         its removal (the same)
#   POST /hub/week/entries/<uid>/move           the drag: a new date,
#                                               start and end (JSON answer
#                                               for a script, else 303)
# Every write needs the login cookie and a same-origin request (main.py
# checks both first). A refused form comes back (400) with what was typed
# and one sentence per field. A save returns to `back` (backlink.safe_back;
# by default the Week of the entry) with the entry's anchor.

import datetime
import urllib.parse

from core import backlink, pages, timeutil, web

from cal import calendars, entries, occur, prefs, weekdata, weekentry
from cal import weekforms, weekpage

ONE_DAY = datetime.timedelta(days=1)


def _today(app):
    return timeutil.today(app.tz, app.wall_clock)


def _rows(app):
    return calendars.listing(app.db)


def week(req):
    try:
        day = weekdata.parse_day(req.arg("d"), _today(req.app))
    except ValueError:
        raise web.HttpError(400) from None
    return web.html(weekpage.page(req.app, day, req.arg("all") == "1"))


# --- the add page and a new entry ---------------------------------------------

def _plus(hhmm, minutes):
    clock = datetime.datetime.combine(datetime.date(2000, 1, 1),
                                      datetime.time.fromisoformat(hhmm))
    later = clock + datetime.timedelta(minutes=minutes)
    return "23:59" if later.date() != clock.date() else later.strftime("%H:%M")


def new_form(req):
    """The add page; `d`, `t` and `end` (the drag) fill the date and the
    times when they are valid (an end left out is the default length),
    anything else is dropped, never refused."""
    app = req.app
    values = dict.fromkeys(weekforms.FIELDS, "")
    day = weekforms.day_of(req.arg("d")) or _today(app)
    values.update(date=day.isoformat(), calendar=prefs.default_calendar(app),
                  wd=[])
    start, end = req.arg("t"), req.arg("end")
    if weekforms.is_time(start):
        values["start"] = start
        values["end"] = end if weekforms.is_time(end) and end > start \
            else _plus(start, prefs.default_minutes(app))
    back = backlink.safe_back(req.arg("back"), weekdata.week_href(day))
    return web.html(weekentry.new_page(_rows(app), values, {}, back))


def _day_of_values(values):
    return values["start"][:10]


def create(req):
    app = req.app
    form = req.form()
    typed_back = weekforms.first(form, "back")
    try:
        wanted = weekforms.parse(form)
        uid, _created = entries.create(app, source="manual", **wanted)
    except weekforms.Refusal as refused:
        return _refused_new(app, form, refused.errors, typed_back)
    except entries.Invalid as error:
        field = error.field if error.field in weekforms.FIELDS else "title"
        return _refused_new(app, form, {field: error.sentence}, typed_back)
    event = entries.get(app, uid)
    back = backlink.safe_back(typed_back, weekdata.week_href(
        _day_of_values(event)))
    return web.redirect(pages.with_anchor(back, uid))


def _refused_new(app, form, errors, typed_back):
    back = backlink.safe_back(typed_back)
    return web.html(weekentry.new_page(_rows(app), weekforms.typed(form),
                                       errors, back), 400)


# --- an entry's page, its edit, delete and move -------------------------------

def _uid(req):
    try:
        uid = urllib.parse.unquote(req.params["uid"], errors="strict")
    except UnicodeDecodeError:
        raise web.HttpError(404) from None
    try:
        return entries.check_uid(uid)
    except entries.Invalid:
        raise web.HttpError(404) from None


def _found(req, day_text):
    """(event, occurrence) of the route's entry, else 404."""
    day = weekdata.day_or_none(day_text) if day_text else None
    event, occ = occur.occurrence(req.app, _uid(req), day)
    if event is None or occ is None:
        raise web.HttpError(404)
    return event, occ


def _back(occ, text):
    return backlink.safe_back(text, weekdata.week_href(
        occur.day_of(occ["start"])))


def entry_page(req):
    event, occ = _found(req, req.arg("d"))
    back = _back(occ, req.arg("back"))
    return web.html(weekentry.entry_page(
        event, occ, _rows(req.app), weekforms.values_of(occ), {}, back))


def _refused_edit(req, event, occ, form, errors, back):
    return web.html(weekentry.entry_page(
        event, occ, _rows(req.app), weekforms.typed(form), errors, back,
        scope=weekforms.first(form, "scope")), 400)


def _change_one(app, event, occ, wanted):
    """A changed date of a series: an exception with what differs."""
    if wanted["calendar"] != event["calendar"]:
        raise weekforms.Refusal({"calendar": "One date keeps the series' "
                                 "calendar; choose All dates to move it."})
    if bool(wanted["all_day"]) != bool(event["all_day"]):
        raise weekforms.Refusal({"date": "Whole day can only change for all "
                                 "dates of a series."})
    values = entries.check(app, **dict(wanted, rule=None, until=None))
    start = entries.parse_stored(values["start"])
    end = entries.parse_stored(values["end"])
    original = occur.unchanged(event, occ["day"])
    same_time = (start, end) == original
    entries.set_exception(
        app, event, occ["day"], "change",
        start=None if same_time else start, end=None if same_time else end,
        **{name: None if values[name] == event[name] else values[name]
           for name in ("title", "place", "notes")})


def _change_all(app, event, occ, wanted):
    """Every date: the series moves by as many days as the date field
    was moved from the date this page showed."""
    shift = occur.day_of(event["start_value"]) - occur.day_of(occ["start"])
    wanted = dict(wanted, start=wanted["start"] + shift,
                  end=wanted["end"] + shift)
    values = entries.check(app, **wanted)
    keep = values["start"][:10] == event["start"][:10] and \
        values["rule"] == event["rule"] and \
        bool(values["all_day"]) == bool(event["all_day"])
    entries.update(app, event["uid"], values, keep_exceptions=keep)


def edit(req):
    app = req.app
    form = req.form()
    event, occ = _found(req, weekforms.first(form, "d"))
    back = _back(occ, weekforms.first(form, "back"))
    scope = weekforms.first(form, "scope") if occ["repeating"] else "all"
    if scope not in weekforms.SCOPES:
        scope = "one"
    if scope == "following" and occ["day"] <= occur.day_of(
            event["start_value"]):
        scope = "all"
    try:
        wanted = weekforms.parse(form)
        if scope == "one":
            _change_one(app, event, occ, wanted)
        elif scope == "following":
            values = entries.check(app, **wanted)
            uid = entries.split(app, event, occ["day"], values)
            return web.redirect(pages.with_anchor(back, uid))
        elif occ["repeating"]:
            _change_all(app, event, occ, wanted)
        else:
            entries.update(app, event["uid"], entries.check(app, **wanted))
    except weekforms.Refusal as refused:
        return _refused_edit(req, event, occ, form, refused.errors, back)
    except entries.Invalid as error:
        field = error.field if error.field in weekforms.FIELDS else "title"
        return _refused_edit(req, event, occ, form, {field: error.sentence},
                             back)
    return web.redirect(pages.with_anchor(back, event["uid"]))


def delete(req):
    app = req.app
    form = req.form()
    event, occ = _found(req, weekforms.first(form, "d"))
    back = backlink.safe_back(weekforms.first(form, "back"),
                              weekdata.week_href(occur.day_of(occ["start"])))
    scope = weekforms.first(form, "scope") if occ["repeating"] else "all"
    if scope not in weekforms.SCOPES:                       # missing or unknown: never the whole series
        scope = "one"
    if scope == "one":
        entries.set_exception(app, event, occ["day"], "skip")
    elif scope == "following":
        entries.end_before(app, event, occ["day"])
    else:
        entries.delete(app, event["uid"])
    return web.redirect(back.split("#", 1)[0])


def _move_times(form, occ):
    """The new (start, end) of a drag: the date and the times, an end
    date when it runs past midnight; Refusal otherwise."""
    day = weekforms.day_of(weekforms.first(form, "date"))
    start = weekforms.hhmm(weekforms.first(form, "start"))
    end = weekforms.hhmm(weekforms.first(form, "end"))
    last = weekforms.day_of(weekforms.first(form, "end_date")) or day
    if day is None or occ["all_day"] or not weekforms.is_time(start) or \
            not weekforms.is_time(end):
        raise weekforms.Refusal({"start": "The entry could not be moved "
                                 "there."})
    begins = datetime.datetime.combine(day, datetime.time.fromisoformat(start))
    ends = datetime.datetime.combine(last, datetime.time.fromisoformat(end))
    if ends <= begins:
        raise weekforms.Refusal({"end": weekforms.SENTENCES["end"]})
    return begins, ends


def move(req):
    """The drag of www/cal/week.js (or any form with the same fields):
    one date of a series changes alone, a plain entry changes its times."""
    app = req.app
    form = req.form()
    event, occ = _found(req, weekforms.first(form, "d"))
    back = _back(occ, weekforms.first(form, "back"))
    try:
        begins, ends = _move_times(form, occ)
        wanted = {"calendar": event["calendar"], "title": occ["title"],
                  "start": begins, "end": ends, "all_day": False,
                  "place": occ["place"], "notes": occ["notes"]}
        if occ["repeating"]:
            _change_one(app, event, occ, wanted)
        else:
            entries.update(app, event["uid"], entries.check(app, **wanted))
    except (weekforms.Refusal, entries.Invalid) as error:
        sentence = (error.sentence if isinstance(error, entries.Invalid)
                    else next(iter(error.errors.values())))
        if req.wants_json():
            return web.as_json({"ok": False, "sentence": sentence}, 400)
        return web.html(pages.error_page(400, sentence, back=back), 400)
    if req.wants_json():
        return web.as_json({"ok": True})
    return web.redirect(pages.with_anchor(back, event["uid"]))
