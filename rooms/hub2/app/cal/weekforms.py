# rooms/hub2/app/cal/weekforms.py — what the Week's entry form means: the
# add page and an entry's page post one form (title, calendar, date,
# "Whole day", from, to, last day, place, notes, and the repeat: how often,
# every N, the weekdays, until a date or N times), read here into the
# keyword arguments of entries.check(), or refused with one sentence per
# wrong field. Only what the user typed: nothing is guessed. values_of()
# is the other way: an occurrence as the form's texts.

import datetime
import re

from cal import entries, rules

YEARS = (1900, 9000)
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TIME_RE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
FIELDS = ("title", "calendar", "date", "all_day", "start", "end", "end_date",
          "place", "notes", "repeat", "interval", "until", "count")
REPEATS = ("", "daily", "weekly", "monthly", "yearly")
SCOPES = ("one", "following", "all")
SENTENCES = {
    "title": "Give it a title of 1 to 200 characters.",
    "calendar": "Choose a calendar from the list.",
    "date": "Give a date, like 2030-05-20.",
    "start": "Give a start time, like 09:00, or tick Whole day.",
    "end": "Give an end time after the start time.",
    "end_date": "The last day cannot be before the first day.",
    "repeat": "Choose how often it repeats.",
    "interval": "Repeat every 1 to 99.",
    "until": "Give the last date of the repeat, like 2030-12-31.",
    "count": "Repeat 1 to 1000 times.",
    "weekdays": "Tick at least one weekday.",
}


class Refusal(ValueError):
    """The form was not accepted; `errors` maps a field to its sentence."""

    def __init__(self, errors):
        super().__init__("refused")
        self.errors = dict(errors)


def first(form, name):
    """The first value of a form field, or ""."""
    values = form.get(name) if form else None
    return values[0] if values else ""


def hhmm(text):
    """A time field's value; "HH:MM:SS" (some browsers) becomes HH:MM."""
    text = (text or "").strip()
    return text[:5] if len(text) == 8 and text[5] == ":" else text


def day_of(text):
    """A date from YYYY-MM-DD in the years 1900 to 9000, else None."""
    text = (text or "").strip()
    if not _DATE_RE.fullmatch(text) or not YEARS[0] <= int(text[:4]) <= \
            YEARS[1]:
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def is_time(text):
    return isinstance(text, str) and _TIME_RE.fullmatch(text) is not None


def _whole(text, low, high):
    text = (text or "").strip()
    if not re.fullmatch(r"[0-9]{1,4}", text):
        return None
    value = int(text)
    return value if low <= value <= high else None


def _times(form, day, last, errors):
    start, end = hhmm(first(form, "start")), hhmm(first(form, "end"))
    if not is_time(start):
        errors["start"] = SENTENCES["start"]
        return None, None
    if not is_time(end):
        errors["end"] = SENTENCES["end"]
        return None, None
    begins = datetime.datetime.combine(day, datetime.time.fromisoformat(start))
    ends = datetime.datetime.combine(last, datetime.time.fromisoformat(end))
    if ends <= begins:
        errors["end"] = SENTENCES["end"]
        return None, None
    return begins, ends


def _repeat(form, errors):
    """(rule dict or None, until date or None) of the repeat fields."""
    freq = first(form, "repeat").strip()
    if freq not in REPEATS:
        errors["repeat"] = SENTENCES["repeat"]
        return None, None
    if not freq:
        return None, None
    rule = {"freq": freq, "interval": 1}
    if first(form, "interval").strip():
        step = _whole(first(form, "interval"), 1, rules.MAX_INTERVAL)
        if step is None:
            errors["interval"] = SENTENCES["interval"]
        else:
            rule["interval"] = step
    if freq == "weekly":
        days = sorted({int(v) for v in form.get("wd", [])
                       if v in ("0", "1", "2", "3", "4", "5", "6")})
        if days:
            rule["weekdays"] = days
    until = None
    if first(form, "until").strip():
        until = day_of(first(form, "until"))
        if until is None:
            errors["until"] = SENTENCES["until"]
    if first(form, "count").strip():
        count = _whole(first(form, "count"), 1, rules.MAX_COUNT)
        if count is None:
            errors["count"] = SENTENCES["count"]
        elif until is not None:
            errors["count"] = "Give a last date or a number of times, not " \
                              "both."
        else:
            rule["count"] = count
    return rule, until


def parse(form):
    """The keyword arguments of entries.check() of the form, or Refusal."""
    errors = {}
    day = day_of(first(form, "date"))
    if day is None:
        errors["date"] = SENTENCES["date"]
    last = day
    typed_last = first(form, "end_date").strip()
    if typed_last and day is not None:
        last = day_of(typed_last)
        if last is None or last < day:
            errors["end_date"] = SENTENCES["end_date"]
            last = None
    all_day = first(form, "all_day") == "on"
    start = end = None
    if day is not None and last is not None:
        if all_day:
            start, end = day, last
        else:
            start, end = _times(form, day, last, errors)
    rule, until = _repeat(form, errors)
    if errors:
        raise Refusal(errors)
    return {"calendar": first(form, "calendar").strip(),
            "title": first(form, "title"), "start": start, "end": end,
            "all_day": all_day, "place": first(form, "place"),
            "notes": first(form, "notes"), "rule": rule, "until": until}


def checked(app, form):
    """parse() and entries.check() together: the stored values, or
    Refusal with every sentence."""
    wanted = parse(form)
    try:
        return entries.check(app, **wanted)
    except entries.Invalid as error:
        field = error.field if error.field in FIELDS else "title"
        raise Refusal({field: error.sentence}) from None


def typed(form):
    """What was typed, for a refused form."""
    values = {name: first(form, name) for name in FIELDS}
    values["all_day"] = "on" if values["all_day"] == "on" else ""
    values["wd"] = [v for v in form.get("wd", []) if len(v) == 1]
    return values


def values_of(occ):
    """An occurrence (occur.py) as the form's texts; "end_date" only for
    an entry of several days."""
    values = dict.fromkeys(FIELDS, "")
    values.update(title=occ["title"], calendar=occ["calendar"],
                  place=occ["place"], notes=occ["notes"], wd=[])
    start, end = occ["start"], occ["end"]
    if occ["all_day"]:
        values.update(date=start.isoformat(), all_day="on")
        if end > start:
            values["end_date"] = end.isoformat()
    else:
        values.update(date=start.date().isoformat(),
                      start=start.strftime("%H:%M"),
                      end=end.strftime("%H:%M"))
        if end.date() != start.date():
            values["end_date"] = end.date().isoformat()
    rule = occ.get("rule")
    if rule:
        values.update(repeat=rule["freq"], interval=str(rule["interval"]),
                      count=str(rule.get("count") or ""),
                      until=occ["until"].isoformat() if occ.get("until")
                      else "")
        values["wd"] = [str(d) for d in rule.get("weekdays", [])]
    return values
