# rooms/hub2/app/cal/weekdata.py — the Week as data: the week of a date,
# its title, the visible hours, the entries of the seven days as the grid
# wants them, the legend and the column headings. Weeks start on Monday;
# a day ends at local midnight. Nothing here changes state.
#
# An occurrence (occur.py) of several days appears on every shown day it
# covers, first and last marked for weekgrid.py; each carries its
# calendar's class of /hub/cal/calendars.css (--cal-colour), the address
# of its page (with ?d=<its date> for a date of a series) and, for the
# drag in www/cal/week.js, the address it moves by.

import datetime
import re

from core import pages

from cal import calendars, occur, prefs

YEARS = (1900, 9000)             # the years `d` may name (else 400)
ALL_HOURS = ("00:00", "00:00")   # weekgrid reads an end of 00:00 as midnight
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ONE_DAY = datetime.timedelta(days=1)


def parse_day(text, today):
    """The `d` argument (YYYY-MM-DD) or today; ValueError otherwise."""
    if not text:
        return today
    if not isinstance(text, str) or not _DATE_RE.fullmatch(text) or \
            not YEARS[0] <= int(text[:4]) <= YEARS[1]:
        raise ValueError("not a date")
    return datetime.date.fromisoformat(text)


def day_or_none(text):
    """A date from YYYY-MM-DD in the years 1900 to 9000, else None."""
    try:
        return parse_day(text, None) if text else None
    except ValueError:
        return None


def monday(day):
    return day - datetime.timedelta(days=day.weekday())


def title(first_day):
    """"Week of Mon 20 May"."""
    return "Week of " + pages.day_label(first_day)


def hours(app, show_all):
    """(start, end) the Week draws: the user's, or the whole day."""
    return ALL_HOURS if show_all else prefs.window(app)


def _iso(day):
    return day if isinstance(day, str) else day.isoformat()


def week_href(day, show_all=False):
    """The Week of a local date, keeping ?all=1."""
    query = [("d", _iso(day))]
    if show_all:
        query.append(("all", "1"))
    return pages.url("week", query=query)


def entry_href(uid, day=None):
    """An entry's page; `day` for one date of a series."""
    return pages.url("week", "entries", uid,
                     query={"d": _iso(day)} if day else None)


def new_href(day, t=None, end=None):
    """The add page with the date (and the drag's times) filled in."""
    query = [("d", _iso(day))]
    if t:
        query.append(("t", t))
    if end:
        query.append(("end", end))
    return pages.url("week", "new", query=query)


def _hhmm(value):
    return value.strftime("%H:%M") if isinstance(value, datetime.datetime) \
        else ""


def grid_entry(occ, day, cls):
    """One occurrence on one of its days, as weekgrid and weekhtml want."""
    first_day = occur.day_of(occ["start"])
    final = occur.last_day(occ["start"], occ["end"])
    timed = not occ["all_day"]
    return {"uid": occ["uid"], "summary": occ["title"],
            "location": occ["place"], "cls": cls, "all_day": occ["all_day"],
            "start_time": _hhmm(occ["start"]) if timed else "",
            "end_time": _hhmm(occ["end"]) if timed else "",
            "first": day == first_day, "last": day == final,
            "date": day.isoformat(), "start_date": first_day.isoformat(),
            "repeating": occ["repeating"],
            "occurrence": occ["day"].isoformat(),
            "href": entry_href(occ["uid"], occ["day"] if occ["repeating"]
                               else None),
            "move": pages.url("week", "entries", occ["uid"], "move")}


def entries(app, first, last):
    """local date (text) -> the entries of the days first..last, in the
    order occur.between gives (whole days first, then by time)."""
    classes = {row["slug"]: calendars.css_class(row)
               for row in calendars.listing(app.db)}
    by_day = {}
    for occ in occur.between(app, first, last):
        cls = classes.get(occ["calendar"], "cal-none")
        day = max(first, occur.day_of(occ["start"]))
        final = min(last, occur.last_day(occ["start"], occ["end"]))
        while day <= final:
            by_day.setdefault(day.isoformat(), []).append(
                grid_entry(occ, day, cls))
            day += ONE_DAY
    for found in by_day.values():
        found.sort(key=lambda e: (e["first"] and not e["all_day"],
                                  e["start_time"] if e["first"] else "",
                                  e["summary"], e["uid"]))
    return by_day


def legend(app):
    """[(calendar row, its class)] in the user's order."""
    return [(row, calendars.css_class(row))
            for row in calendars.listing(app.db)]


def day_heads(first_day, today):
    """date text -> the heading of its column: label, add page, today."""
    heads = {}
    for offset in range(7):
        current = first_day + datetime.timedelta(days=offset)
        heads[current.isoformat()] = {
            "label": "%s %d" % (_DAYS[current.weekday()], current.day),
            "long": pages.day_label(current),
            "new_href": new_href(current), "is_today": current == today}
    return heads
