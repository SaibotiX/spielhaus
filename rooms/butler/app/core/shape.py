# rooms/butler/app/core/shape.py — how a room's answer is cut down before it
# leaves the butler. Nothing a room says is passed on whole: an errand
# picks the fields it names, and every text among them goes through clean()
# (no control characters, one line, a cap), so a title or a message from a
# room is short plain text when Claude reads it. A room's text is data: it
# can hold anything a release name or a web page holds.

import datetime
import html
import os
import re
import zoneinfo

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
_UNITS = ("B", "KB", "MB", "GB", "TB")


def _gigabytes(name, default):
    """A whole number of gigabytes from the environment, or `default` when
    it is unset or not a whole number."""
    value = os.environ.get(name, "").strip()
    return int(value) if value.isdigit() else default


# Where the house pauses downloads, in whole GB free on the data disk. The
# Usenet client pauses itself below USENET_LOW_GB (rooms/usenet/wire.sh:
# download_free, complete_free). The torrents room's disk guard
# (rooms/torrents/tick.sh) stops the downloading torrents below
# SPIELHAUS_DISK_LOW_GB and starts them again above SPIELHAUS_DISK_OK_GB;
# the butler reads both settings as the guard does (compose.yaml passes
# them in), with the same defaults. PAUSES is how the help says it.
USENET_LOW_GB = 12
DISK_LOW_GB = _gigabytes("SPIELHAUS_DISK_LOW_GB", 12)
DISK_OK_GB = _gigabytes("SPIELHAUS_DISK_OK_GB", 20)
PAUSE_LOW_GB = max(USENET_LOW_GB, DISK_LOW_GB)     # below this some download pauses
PAUSES = ("below %d GB free" % USENET_LOW_GB if DISK_LOW_GB == USENET_LOW_GB
          else "below %d GB free (Usenet) or %d GB free (torrents)"
          % (USENET_LOW_GB, DISK_LOW_GB))


def clean(value, cap=200):
    """`value` as one line of at most `cap` characters, or None for
    nothing. Numbers and booleans become their text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str):
        if isinstance(value, (int, float)):
            value = str(value)
        else:
            return None
    text = " ".join(_CONTROL.sub(" ", value).split())
    if len(text) > cap:
        text = text[:max(1, cap - 1)].rstrip() + "…"
    return text


def name(value, cap=200):
    """A release's name as clean() gives it, with the HTML entities some
    indexers leave in a name (&amp;, &eacute;, &hellip;) written as the
    letters they stand for, so that a name reads like the title it is
    compared with. It is decoded first and cleaned after: an entity cannot
    bring a control character in. Only for names of releases and downloads,
    never for a file's name (a path is taken as the Files room shows it)."""
    return clean(html.unescape(value) if isinstance(value, str) else value, cap)


LARGEST = 10 ** 18                      # no id, count or size of a room comes near it


def whole(value, default=None):
    """`value` as an int when it is a number (or digits) a room could
    mean, else `default`: no truth value, not NaN, nothing as large as
    LARGEST (reckoning with such a number would raise somewhere)."""
    if isinstance(value, bool):
        return default
    if isinstance(value, float):
        if value != value or abs(value) >= LARGEST:
            return default
        return int(value)
    if (isinstance(value, str) and len(value) <= 40
            and value.strip().lstrip("-").isdigit()):
        value = int(value.strip())
    if isinstance(value, int) and abs(value) < LARGEST:
        return value
    return default


def size(count):
    """A byte count as text ("1.4 GB"), None when it is no number. Counted
    in units of 1024, as every room of the house counts (the stores' own
    limits and words, the download clients, the disk guard, disk() below):
    a size and the limit a room names for it are then one measure."""
    number = whole(count)
    if number is None or number < 0:
        return None
    value = float(number)
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return "%d B" % value
            return ("%.1f %s" % (value, unit)).replace(".0 ", " ")
        value /= 1024.0
    return None


def disk(count):
    """Free space as the house counts it ("11.6 GB", in units of 1024, as
    the disk guard and the Usenet client do); None when it is no number."""
    number = whole(count)
    if number is None or number < 0:
        return None
    return ("%.1f GB" % (number / float(1024 ** 3))).replace(".0 ", " ")


def percent(done, total):
    """How much of `total` is done, 0 to 100; None when unknown. 100 only
    when all of it is: what still lacks a little is 99, never "100
    percent" beside a state that says downloading."""
    done, total = whole(done), whole(total)
    if done is None or not total or total < 0:
        return None
    if done >= total:
        return 100
    return max(0, min(99, int(round(100.0 * done / total))))


_MOMENT = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2})?"
                     r"(?:[.,]\d+)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?\s*$")
LOCAL = " local"


def house_zone(name=None):
    """The house's time zone (the container's TZ), or None when it is not
    set or this Python has no zone data for it."""
    name = os.environ.get("TZ", "") if name is None else name
    if not name:
        return None
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return None


def time_of_day(when):
    """A moment of the butler's own clock (seconds) as the time of day in
    UTC, to the second ("14:50:45Z"): from when something is taken again,
    said as a confirm handle says until when it is good."""
    return datetime.datetime.fromtimestamp(
        when, datetime.timezone.utc).strftime("%H:%M:%SZ")


def moment(value, local=False, zone=None):
    """A time as a room writes it, cut to the minute and always said in
    UTC ("2030-05-20T20:31Z"): a time with another offset is converted. A
    time without any zone is passed on as it is, unless `local` says the
    room writes the house's own time: that one is converted too (`zone`,
    else the container's TZ), or marked "2030-05-20T20:31 local" when the
    zone is not known, so nobody takes it for UTC. A bare date stays a
    date. None for anything else."""
    if not isinstance(value, str):
        return None
    found = _MOMENT.match(value.strip())
    if found is None:
        found = re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip())
        return found.group(0) if found else None
    year, month, day, hour, minute = (int(part) for part in found.group(1, 2, 3, 4, 5))
    plain = "%04d-%02d-%02dT%02d:%02d" % (year, month, day, hour, minute)
    offset = found.group(6)
    if offset == "Z":
        return plain + "Z"
    try:
        stamp = datetime.datetime(year, month, day, hour, minute)
    except ValueError:
        return None
    if offset:
        sign = -1 if offset[0] == "-" else 1
        digits = offset[1:].replace(":", "")
        shift = datetime.timedelta(hours=int(digits[:2]),
                                   minutes=int(digits[2:4] or 0))
        try:
            return (stamp - sign * shift).strftime("%Y-%m-%dT%H:%MZ")
        except OverflowError:           # the first or the last day there is: no moment
            return None
    if not local:
        return plain
    zone = zone or house_zone()
    if zone is None:
        return plain + LOCAL
    try:
        return stamp.replace(tzinfo=zone).astimezone(
            datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    except (ValueError, OverflowError, OSError):
        return plain + LOCAL


def titled(title, year):
    """A title with its year in brackets, "A Film (1999)". A title that
    names that year at its end already (a room adds it to tell two works
    of one name apart) is left as it is: the year is said once."""
    year = whole(year)
    if not title or not year or re.search(r"\(%d\)\s*$" % year, title):
        return title
    return "%s (%d)" % (title, year)


def capped(items, cap):
    """(the first `cap` of `items`, how many were left out)."""
    items = list(items)
    return items[:cap], max(0, len(items) - cap)


def listing(name, items, cap):
    """{name: the first `cap` items, "more": the rest's count when any}."""
    shown, more = capped(items, cap)
    out = {name: shown}
    if more:
        out["more"] = more
    return out


def field(obj, *path, default=None):
    """obj[path[0]][path[1]]... for dicts, `default` when anything on the
    way is missing or no dict."""
    for key in path:
        if not isinstance(obj, dict):
            return default
        obj = obj.get(key)
    return default if obj is None else obj
