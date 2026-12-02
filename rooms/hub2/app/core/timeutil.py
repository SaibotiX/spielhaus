# rooms/hub2/app/core/timeutil.py — time for the hub: local wall time to
# UTC instants and back, the local date, and the text forms the stored
# rows and the iCalendar reader and writer use. Pure: no database, no
# clock unless one is given.
#
# Every stored time is a UTC instant plus the local date. Local time comes
# from zoneinfo.ZoneInfo(<the TZ name the app reads>); every function takes
# the zone (a name or a ZoneInfo) as a parameter and none reads the clock
# unless it is given one (`clock`: a callable returning an aware datetime).
#
# The two DST rules (for a zone with daylight saving time):
# - a repeated local time (in the hour the clocks are set back)
#   is the first of the two, fold=0 (the summer-time instant);
# - a local time that does not exist (in the hour the clocks skip)
#   moves forward by the length of the gap: it is read with the offset in
#   force before the change, so with a skip from 02:00 to 03:00, 02:30
#   becomes 03:30 local. That is zoneinfo's own fold=0 behaviour.

import datetime
import re
import zoneinfo

UTC = datetime.timezone.utc

_HHMM_RE = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?")
_ICAL_UTC_RE = re.compile(r"([0-9]{8})T([0-9]{6})Z")
_ICAL_LOCAL_RE = re.compile(r"([0-9]{8})T([0-9]{6})")
_ICAL_DATE_RE = re.compile(r"[0-9]{8}")
_DURATION_RE = re.compile(
    r"([+-]?)P(?:([0-9]+)W|(?:([0-9]+)D)?(?:T(?:([0-9]+)H)?(?:([0-9]+)M)?"
    r"(?:([0-9]+)S)?)?)")
_ZONE_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+){0,3}")


# --- zones and the clock ------------------------------------------------------

def zone(tz):
    """A ZoneInfo for a zone name (or the ZoneInfo itself). Raises
    ValueError for an empty, malformed or unknown name."""
    if isinstance(tz, datetime.tzinfo):
        return tz
    if not isinstance(tz, str) or not _ZONE_NAME_RE.fullmatch(tz) \
            or len(tz) > 64:
        raise ValueError("not a zone name")
    try:
        return zoneinfo.ZoneInfo(tz)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError("unknown zone") from None


def known_zone(name):
    """The ZoneInfo of an IANA name, or None (for a client's TZID)."""
    try:
        return zone(name)
    except ValueError:
        return None


def utc_now(clock=None):
    """Now as an aware UTC datetime, whole seconds; `clock` (a callable
    returning an aware datetime) replaces the real clock when given."""
    now = clock() if clock is not None else datetime.datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("the clock must return an aware datetime")
    return now.astimezone(UTC).replace(microsecond=0)


def today(tz, clock=None):
    """The local date now ("today" is the local date)."""
    return local_date(utc_now(clock), tz)


# --- local time and UTC instants ----------------------------------------------

def parse_hhmm(value):
    """A datetime.time from "HH:MM" or "HH:MM:SS" (or a time, returned
    without zone and fold)."""
    if isinstance(value, datetime.time):
        return value.replace(tzinfo=None, fold=0)
    match = _HHMM_RE.fullmatch(value or "")
    if not match:
        raise ValueError("not a HH:MM time")
    return datetime.time(int(match.group(1)), int(match.group(2)),
                         int(match.group(3) or 0))


def local_to_utc(day, hhmm, tz, fold=0):
    """The UTC instant of local wall time `hhmm` on local date `day`
    (fold=0 for a repeated hour, forward for a missing one; see above).
    The hub never passes fold=1."""
    wall = datetime.datetime.combine(day, parse_hhmm(hhmm))
    return local_naive_to_utc(wall, tz, fold)


def local_naive_to_utc(wall, tz, fold=0):
    """A naive local datetime (a floating iCalendar time) as a UTC
    instant, under the same two rules."""
    aware = wall.replace(tzinfo=zone(tz), fold=fold)
    return aware.astimezone(UTC).replace(microsecond=0)


def as_utc(instant):
    """An aware datetime in UTC, whole seconds; a naive one is refused."""
    if not isinstance(instant, datetime.datetime) or instant.tzinfo is None:
        raise ValueError("an aware datetime is needed")
    return instant.astimezone(UTC).replace(microsecond=0)


def utc_to_local(instant, tz):
    """The aware local datetime of a UTC instant."""
    return as_utc(instant).astimezone(zone(tz))


def local_date(instant, tz):
    return utc_to_local(instant, tz).date()


# --- text forms -----------------------------------------------------------------

def utc_text(instant):
    """The stored form: YYYY-MM-DDTHH:MM:SSZ."""
    return as_utc(instant).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_text(text):
    value = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return value.replace(tzinfo=UTC)


def ical_utc(instant):
    """iCalendar UTC form: YYYYMMDDTHHMMSSZ."""
    return as_utc(instant).strftime("%Y%m%dT%H%M%SZ")


def ical_date(day):
    """iCalendar DATE form: YYYYMMDD."""
    if isinstance(day, datetime.datetime):
        raise ValueError("a date is needed, not a datetime")
    return day.strftime("%Y%m%d")


def parse_ical_utc(text):
    match = _ICAL_UTC_RE.fullmatch(text)
    if not match:
        raise ValueError("not an iCalendar UTC time")
    value = datetime.datetime.strptime(match.group(1) + match.group(2),
                                       "%Y%m%d%H%M%S")
    return value.replace(tzinfo=UTC)


def parse_ical_local(text):
    """A floating (or TZID) iCalendar time as a naive datetime."""
    match = _ICAL_LOCAL_RE.fullmatch(text)
    if not match:
        raise ValueError("not an iCalendar local time")
    return datetime.datetime.strptime(match.group(1) + match.group(2),
                                      "%Y%m%d%H%M%S")


def parse_ical_date(text):
    if not _ICAL_DATE_RE.fullmatch(text):
        raise ValueError("not an iCalendar date")
    return datetime.datetime.strptime(text, "%Y%m%d").date()


def parse_duration(text):
    """A timedelta from an iCalendar DURATION; ValueError otherwise."""
    match = _DURATION_RE.fullmatch((text or "").strip())
    if not match or match.group(0).endswith("T") \
            or all(group is None for group in match.groups()[1:]):
        raise ValueError("not an iCalendar duration")
    sign, weeks, days, hours, minutes, secs = match.groups()
    total = datetime.timedelta(
        weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0),
        minutes=int(minutes or 0), seconds=int(secs or 0))
    return -total if sign == "-" else total
