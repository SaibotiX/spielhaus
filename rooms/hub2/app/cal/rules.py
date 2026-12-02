# rooms/hub2/app/cal/rules.py — repeating entries as pure arithmetic over
# local dates: the rule's normal form, its first date and the original
# dates of its occurrences in a range. Nothing here reads a database or
# the clock.
#
# A rule is stored as JSON on its event:
#   {"freq": "daily"|"weekly"|"monthly"|"yearly", "interval": N,
#    "weekdays": [0..6] (weekly only; 0 is Monday), "count": N (optional)}
# and the event's `until` column (a local date, inclusive) ends it by date;
# a rule has a count or an until or neither, never both. The event's start
# date is the series' first date: a weekly rule's start lies on one of its
# weekdays (first_date moves a new event there). A monthly rule on a day a
# month lacks skips that month and a yearly 29 February skips common
# years, and a skipped date is not counted. Expansion happens in local
# dates (the event's wall time is put on each date afterwards), so a
# series keeps its wall time across a DST change. Every expansion stops at
# MAX_OCCURRENCES dates per event and query; a rule without a count jumps
# close to the range first, so an old daily series costs nothing.

import datetime
import json

FREQS = ("daily", "weekly", "monthly", "yearly")
FREQ_WORDS = {"daily": ("day", "days"), "weekly": ("week", "weeks"),
              "monthly": ("month", "months"), "yearly": ("year", "years")}
WEEKDAY_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WEEKDAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MAX_OCCURRENCES = 1000
MAX_COUNT = 1000
MAX_INTERVAL = 99
_STEP_GUARD = 50000          # candidate dates looked at per expansion
ONE_DAY = datetime.timedelta(days=1)


class RuleError(ValueError):
    """A rule that is not valid; the message is one sentence."""


def _weekday(value):
    if isinstance(value, bool):
        raise RuleError("A weekday must be Monday to Sunday.")
    if isinstance(value, int) and 0 <= value <= 6:
        return value
    if isinstance(value, str) and value.strip().upper() in WEEKDAY_CODES:
        return WEEKDAY_CODES.index(value.strip().upper())
    raise RuleError("A weekday must be Monday to Sunday.")


def _whole(value, low, high, sentence):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not low <= value <= high:
        raise RuleError(sentence)
    return value


def normalise(rule, start_day, until=None):
    """(rule dict in normal form, until date or None) for a rule given as a
    dict or its JSON text, or (None, None) for no rule. A "until" inside
    the dict is taken as the until. Raises RuleError."""
    if rule is None or rule == "" or rule == {}:
        return None, None
    if isinstance(rule, str):
        try:
            rule = json.loads(rule)
        except ValueError:
            raise RuleError("The repeat rule is not readable.") from None
    if not isinstance(rule, dict):
        raise RuleError("The repeat rule is not readable.")
    freq = rule.get("freq")
    if freq not in FREQS:
        raise RuleError("Repeat daily, weekly, monthly or yearly.")
    out = {"freq": freq,
           "interval": _whole(rule.get("interval", 1), 1, MAX_INTERVAL,
                              "Repeat every 1 to 99 %s." % FREQ_WORDS[freq][1])}
    if freq == "weekly":
        days = rule.get("weekdays") or [start_day.weekday()]
        if not isinstance(days, (list, tuple)):
            raise RuleError("A weekday must be Monday to Sunday.")
        out["weekdays"] = sorted({_weekday(day) for day in days})
    count = rule.get("count")
    if count is not None:
        out["count"] = _whole(count, 1, MAX_COUNT,
                              "Repeat 1 to 1000 times.")
    until = until if until is not None else rule.get("until")
    if isinstance(until, str):
        try:
            until = datetime.date.fromisoformat(until[:10])
        except ValueError:
            raise RuleError("The last date of the repeat is not a date.") \
                from None
    if isinstance(until, datetime.datetime):
        until = until.date()
    if until is not None and not isinstance(until, datetime.date):
        raise RuleError("The last date of the repeat is not a date.")
    if until is not None and "count" in out:
        raise RuleError("Give a last date or a number of times, not both.")
    if until is not None and until < start_day:
        raise RuleError("The repeat cannot end before the first date.")
    return out, until


def as_json(rule):
    """The stored text of a rule in normal form (None stays None)."""
    if rule is None:
        return None
    return json.dumps(rule, sort_keys=True, separators=(",", ":"))


def from_json(text):
    return json.loads(text) if text else None


def _months(day, other):
    return (other.year - day.year) * 12 + other.month - day.month


def _candidates(rule, start, skip_to):
    """Every date the rule names from `start` on, ascending, beginning
    near `skip_to` (a date after which the caller wants dates)."""
    freq, step = rule["freq"], rule["interval"]
    if freq == "daily":
        k = max(0, (skip_to - start).days // step) if skip_to else 0
        while True:
            yield start + datetime.timedelta(days=k * step)
            k += 1
    if freq == "weekly":
        monday = start - datetime.timedelta(days=start.weekday())
        k = max(0, (skip_to - monday).days // 7 // step) if skip_to else 0
        while True:
            base = monday + datetime.timedelta(weeks=k * step)
            for weekday in rule["weekdays"]:
                day = base + datetime.timedelta(days=weekday)
                if day >= start:
                    yield day
            k += 1
    months = 1 if freq == "monthly" else 12
    k = max(0, _months(start, skip_to) // (months * step)) if skip_to else 0
    while True:
        index = start.month - 1 + k * step * months
        year, month = start.year + index // 12, index % 12 + 1
        if year > 9999:
            return
        try:
            yield datetime.date(year, month, start.day)
        except ValueError:
            yield None                  # skipped, never clamped
        k += 1


def days_between(rule, until, start, first, last, cap=MAX_OCCURRENCES):
    """The original dates of the series in first..last (inclusive),
    ascending, at most `cap` of them. `start` is the series' first date."""
    if rule is None:
        return [start] if first <= start <= last else []
    count = rule.get("count")
    skip_to = None if count else first
    found, seen, steps = [], 0, 0
    for day in _candidates(rule, start, skip_to):
        steps += 1
        if steps > _STEP_GUARD:
            break
        if day is None:
            continue
        if day > last or (until is not None and day > until):
            break
        seen += 1
        if count and seen > count:
            break
        if day >= first:
            found.append(day)
            if len(found) >= cap:
                break
    return found


def is_day_of(rule, until, start, day):
    """True when `day` is one of the series' original dates."""
    return days_between(rule, until, start, day, day) == [day]


def first_date(rule, start):
    """The first date on or after `start` the rule names (a weekly rule
    on other weekdays moves a new event there)."""
    if rule is None:
        return start
    found = days_between(dict(rule, count=None) if rule.get("count")
                         else rule, None, start, start,
                         start + datetime.timedelta(days=366 * 9), cap=1)
    return found[0] if found else start


def count_before(rule, until, start, day):
    """How many original dates lie before `day` (for a split of a series
    with a count)."""
    if day <= start:
        return 0
    return len(days_between(rule, until, start, start, day - ONE_DAY,
                            cap=MAX_COUNT + 1))


def last_day(rule, until, start):
    """The last original date of a finite series, or None when it runs on
    without end."""
    if rule is None:
        return start
    if until is None and not rule.get("count"):
        return None
    horizon = until or datetime.date(9999, 12, 31)
    found = days_between(rule, until, start, start, horizon,
                         cap=MAX_COUNT + 1)
    return found[-1] if found else None


def describe(rule, until):
    """The rule in words: "Every week on Mon, Wed until Fri 31 May 2030"."""
    if rule is None:
        return ""
    one, many = FREQ_WORDS[rule["freq"]]
    step = rule["interval"]
    words = "Every %s" % one if step == 1 else "Every %d %s" % (step, many)
    if rule["freq"] == "weekly":
        words += " on " + ", ".join(WEEKDAY_NAMES[d] for d in rule["weekdays"])
    if rule.get("count"):
        words += ", %d times" % rule["count"]
    if until is not None:
        words += " until %s %d %s %d" % (
            WEEKDAY_NAMES[until.weekday()], until.day,
            ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
             "Oct", "Nov", "Dec")[until.month - 1], until.year)
    return words
