# rooms/hub2/app/cal/csvread.py — CSV files into entries. The header
# line names the columns (in any order; title and date are required, the
# others may be left out):
#   title,date,start,end,end_date,calendar,place,notes,repeat
#   date and end_date  YYYY-MM-DD; end_date is the last day of an entry
#                      of several days
#   start and end      HH:MM; both empty: a whole-day entry; end empty:
#                      one hour after the start
#   calendar           a calendar's name or short name; empty or unknown:
#                      the calendar chosen on the import page
#   repeat             empty, or daily|weekly|monthly|yearly, then
#                      optionally /N (every N), " on MO,WE" (weekly), and
#                      " until YYYY-MM-DD" or " xN" (N times), such as
#                      "weekly/2 on MO,TH until 2031-01-31" or "daily x5"
#
# Every row's uid is a hash of its cells, so the same file twice adds
# nothing. A bad row is refused with its line number and a sentence; the
# good rows of the file are still read.

import csv
import datetime
import hashlib
import io
import re

from cal import entries, parsed, rules

SIMPLE = ("title", "date", "start", "end", "end_date", "calendar", "place",
          "notes", "repeat")
MAX_ROWS = 20000
DEFAULT_MINUTES = 60
_ISO_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_TIME_RE = re.compile(r"([01]?[0-9]|2[0-3]):([0-5][0-9])(?::[0-5][0-9])?")
_REPEAT_RE = re.compile(
    r"(daily|weekly|monthly|yearly)(?:\s*/\s*([0-9]{1,2}))?"
    r"(?:\s+on\s+([A-Za-z]{2}(?:\s*,\s*[A-Za-z]{2})*))?"
    r"(?:\s+(?:until\s+(\S+)|x\s*([0-9]{1,4})))?", re.I)


def _header(text):
    first = text.split("\n", 1)[0].rstrip("\r")
    try:
        cells = next(csv.reader([first]))
    except (csv.Error, StopIteration):
        return None
    return [cell.strip() for cell in cells]


def header_kind(text):
    """"simple" or None by the header line."""
    cells = _header(text)
    if not cells:
        return None
    names = [cell.lower() for cell in cells]
    if "title" in names and "date" in names:
        return "simple"
    return None


def day_of(text):
    """A date from YYYY-MM-DD; ValueError otherwise."""
    match = _ISO_RE.fullmatch((text or "").strip())
    if not match:
        raise ValueError("not a date")
    year, month, day = (int(p) for p in match.groups())
    return datetime.date(year, month, day)


def time_of(text):
    match = _TIME_RE.fullmatch((text or "").strip())
    if not match:
        raise ValueError("not a time")
    return datetime.time(int(match.group(1)), int(match.group(2)))


def repeat_of(text):
    """(rule, until) of a repeat cell, or (None, None) when empty;
    ValueError with the sentence otherwise."""
    text = " ".join((text or "").split())
    if not text:
        return None, None
    match = _REPEAT_RE.fullmatch(text)
    if not match:
        raise ValueError("the repeat column reads like none of daily, "
                         "weekly, monthly or yearly")
    freq, step, days, until, count = match.groups()
    rule = {"freq": freq.lower(), "interval": int(step or 1)}
    if days:
        if rule["freq"] != "weekly":
            raise ValueError("weekdays go with weekly only")
        codes = [code.strip().upper() for code in days.split(",")]
        if any(code not in rules.WEEKDAY_CODES for code in codes):
            raise ValueError("the weekdays are MO, TU, WE, TH, FR, SA, SU")
        rule["weekdays"] = [rules.WEEKDAY_CODES.index(c) for c in codes]
    if count:
        rule["count"] = int(count)
    return rule, (day_of(until) if until else None)


def _uid(prefix, cells):
    text = "\x1f".join(" ".join(cell.split()) for cell in cells)
    return prefix + hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _simple_row(get, line):
    """The entry of one row of the simple format; ValueError otherwise."""
    title = get("title").strip()
    try:
        day = day_of(get("date"))
    except ValueError:
        raise ValueError("the date is not like 2030-05-20") from None
    last = day
    if get("end_date").strip():
        try:
            last = day_of(get("end_date"))
        except ValueError:
            raise ValueError("the end_date is not like 2030-05-20") from None
    start_text, end_text = get("start").strip(), get("end").strip()
    entry = {"title": title, "place": get("place"), "notes": get("notes"),
             "source": "csv"}
    if not start_text and not end_text:
        entry.update(start=day, end=last, all_day=True)
    else:
        try:
            begins = datetime.datetime.combine(day, time_of(start_text))
        except ValueError:
            raise ValueError("the start is not like 09:00") from None
        if end_text:
            try:
                ends = datetime.datetime.combine(last, time_of(end_text))
            except ValueError:
                raise ValueError("the end is not like 10:30") from None
        else:
            ends = begins + datetime.timedelta(minutes=DEFAULT_MINUTES)
        entry.update(start=begins, end=ends, all_day=False)
    rule, until = repeat_of(get("repeat"))
    if rule is not None:
        entry.update(rule=rule, until=until)
    entry["uid"] = _uid("csv-", [get(name) for name in SIMPLE
                                 if name != "calendar"])
    return entry


def _check(entry, result, line, calendar_name=""):
    """Refuse at parse time what create() would refuse on its texts and
    times, so a refusal names its line; the rest is added."""
    try:
        entries.check_texts(entry["title"], entry["place"], entry["notes"])
        entries.check_times(entry["start"], entry["end"], entry["all_day"],
                            datetime.timezone.utc)
        day = entry["start"].date() if entry["all_day"] is False \
            else entry["start"]
        rules.normalise(entry.get("rule"), day, entry.get("until"))
    except entries.Invalid as error:
        result.refuse(line, "Line %d was left out: %s" % (line,
                                                          error.sentence))
        return
    except rules.RuleError as error:
        result.refuse(line, "Line %d was left out: %s" % (line, error))
        return
    result.add(entry, line, calendar_name)


def parse(data):
    """A ParseResult of a CSV file."""
    result = parsed.ParseResult()
    result.kind = "csv"
    text = parsed.decode(data or b"")
    if text is None:
        result.refuse(1, "The file is not text.")
        return result
    kind = header_kind(text)
    if kind is None:
        result.refuse(1, "The first line is not a known header: give the "
                      "columns title,date,start,end,end_date,calendar,"
                      "place,notes,repeat (title and date at least).")
        return result
    names = [cell.lower() for cell in _header(text)]
    unknown = [name for name in names if name not in SIMPLE]
    if unknown:
        result.refuse(1, "The header has columns the hub does not know: "
                      "%s." % ", ".join(unknown)[:120])
        return result
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        next(reader)
        for row in reader:
            line = reader.line_num
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(result.entries) + len(result.refused) >= MAX_ROWS:
                result.refuse(line, "The file has more than %d rows; the "
                              "rest was left out." % MAX_ROWS)
                break
            if len(row) != len(names):
                result.refuse(line, "Line %d has %d cells, the header %d; "
                              "left out." % (line, len(row), len(names)))
                continue
            cell = dict(zip(names, row))

            def get(name, cell=cell):
                return cell.get(name, "")

            try:
                entry = _simple_row(get, line)
            except ValueError as error:
                result.refuse(line, "Line %d was left out: %s." % (
                    line, str(error).rstrip(".")))
                continue
            _check(entry, result, line, get("calendar").strip())
    except csv.Error:
        result.refuse(reader.line_num, "Line %d is not valid CSV (a quote "
                      "is not closed); the rest was left out."
                      % reader.line_num)
    return result
