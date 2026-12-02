# rooms/butler/app/rooms/caldavtext.py — the iCalendar text of the calendar
# room (rooms/caldav.py, rooms/caldavcare.py): a small reader that takes
# the fields an errand names and nothing else, the writer of a new entry,
# and Entry, which changes an entry that is there.
#
# An entry on the server is the user's own data, and a CalDAV client
# wrote most of it: alarms, repetition rules, time zones, guests, fields
# of its own. Entry therefore never builds an entry anew from the few
# fields the butler reads. It keeps the text line by line and replaces,
# adds or removes single lines of one component; every other line goes
# back as it came. A changed line keeps what stands before its colon (its
# parameters, such as a time zone).
#
# An alert is an alarm inside the entry: it belongs to the entry, moves
# with it and goes with it (a reminder is an entry of its own in a
# reminder list and does neither). The butler writes
# one kind, shown that long before the start ("15m", "2h", "1d"), reads
# every alarm an entry has, and calls one of another kind "other". An
# alarm that shows nothing (a client's mark for "no alert") is none.

import datetime
import re

PRODID = "-//Spielhaus//Butler//EN"
STAMP = re.compile(r"(\d{8})(?:T(\d{6})(Z?))?")
ALARMS = ("VALARM",)                    # read_component's key for an entry's alerts
ALERT = re.compile(r"(\d{1,5}) ?([mhd])")
MINUTES = {"m": 1, "h": 60, "d": 1440}
ALERT_MOST = 28 * 1440                  # an alert stands four weeks before the start at most
LENGTH = re.compile(r"-?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


# ---- the reader ----------------------------------------------------------

def unfold(text):
    """The logical lines of iCalendar text: a line starting with a space or
    a tab continues the one before."""
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        elif line:
            lines.append(line)
    return lines


def _cut(line):
    """Where the value of a content line begins: the place of the first
    colon outside quotes, -1 when it has none."""
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            return index
    return -1


def _split(line):
    """(NAME, {PARAM: value}, value) of one content line."""
    cut = _cut(line)
    if cut < 0:
        return None, {}, ""
    head, value = line[:cut], line[cut + 1:]
    parts = head.split(";")
    params = {}
    for part in parts[1:]:
        key, _, val = part.partition("=")
        params[key.strip().upper()] = val.strip().strip('"')
    return parts[0].strip().upper(), params, value


def unescape(value):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN"
                  else m.group(1), value)


def read_component(text, kind):
    """{NAME: (params, value)} of the first `kind` component (VEVENT or
    VTODO), its own properties only (not those of a nested alarm). Its
    alerts, as alert_of() words them, are under the key ALARMS."""
    found, depth, alarm = None, 0, None
    for line in unfold(text):
        name, params, value = _split(line)
        if name == "BEGIN":
            if found is None and value.strip().upper() == kind:
                found, depth = {}, 1
            elif found is not None:
                depth += 1
                if depth == 2 and value.strip().upper() == "VALARM":
                    alarm = {}
        elif name == "END" and found is not None:
            depth -= 1
            if depth == 0:
                return found
            if depth == 1 and alarm is not None:
                if alert_of(alarm):
                    found.setdefault(ALARMS, []).append(alert_of(alarm))
                alarm = None
        elif found is not None and depth == 1 and name:
            found.setdefault(name, (params, value))
        elif alarm is not None and depth == 2 and name:
            alarm.setdefault(name, (params, value))
    return found


def when(value):
    """An iCalendar date or date-time as the butler writes it."""
    value = (value or "").strip()
    found = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})\d{2}(Z?))?",
                         value)
    if found is None:
        return None
    year, month, day, hour, minute, zone = found.groups()
    if hour is None:
        return "%s-%s-%s" % (year, month, day)
    return "%s-%s-%sT%s:%s%s" % (year, month, day, hour, minute, zone)


def form(prop):
    """(the moment, its form) of a property (params, value) that holds a
    day or a time: a date with "date", a datetime with "utc" (it ends in
    Z) or "local" (floating, or in the zone its parameters name). None
    when it is neither."""
    found = STAMP.fullmatch((prop[1] or "").strip())
    if found is None:
        return None
    try:
        if found.group(2) is None:
            day = datetime.datetime.strptime(found.group(1), "%Y%m%d")
            return day.date(), "date"
        moment = datetime.datetime.strptime(found.group(1) + found.group(2),
                                            "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return moment, "utc" if found.group(3) else "local"


def stamp(moment, kind):
    """A day or a time as iCalendar text in the form `kind`."""
    if kind == "date":
        return moment.strftime("%Y%m%d")
    return moment.strftime("%Y%m%dT%H%M%S") + ("Z" if kind == "utc" else "")


# ---- an alert --------------------------------------------------------------

def alert_minutes(text):
    """How many minutes before the start an alert given as "15m", "2h" or
    "1d" stands ("0m" is at the start); None for anything else and for
    more than four weeks."""
    found = ALERT.fullmatch(text.strip().lower())
    if found is None:
        return None
    minutes = int(found.group(1)) * MINUTES[found.group(2)]
    return minutes if minutes <= ALERT_MOST else None


def alert_word(minutes):
    """Minutes before the start in the form an errand takes and shows."""
    for unit in ("d", "h"):
        if minutes and minutes % MINUTES[unit] == 0:
            return "%d%s" % (minutes // MINUTES[unit], unit)
    return "%dm" % minutes


def alarm_lines(minutes):
    """The lines of an alarm a CalDAV client shows `minutes` before the
    start of the entry they are put into."""
    word = alert_word(minutes).upper()
    trigger = "PT0S" if not minutes else ("-P" if word.endswith("D") else "-PT") + word
    return ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Reminder",
            "TRIGGER:" + trigger, "END:VALARM"]


def alert_of(alarm):
    """One alarm ({NAME: (params, value)}) as an errand shows it: "15m",
    "2h", "1d" for an alert that long before the start, "other" for every
    other kind (after the start, before the end, at a fixed moment), None
    for one that shows nothing."""
    action = alarm.get("ACTION", ({}, ""))[1].strip().upper()
    if "TRIGGER" not in alarm or action == "NONE":
        return None
    params, value = alarm["TRIGGER"]
    value = value.strip().upper()
    found = LENGTH.fullmatch(value)
    if (found is None or value in ("P", "-P")
            or params.get("RELATED", "START").upper() != "START"
            or params.get("VALUE", "DURATION").upper() != "DURATION"):
        return "other"
    weeks, days, hours, minutes, seconds = (int(part or 0) for part in found.groups())
    total = ((weeks * 7 + days) * 24 + hours) * 60 + minutes
    if seconds or total > ALERT_MOST or (total and not value.startswith("-")):
        return "other"
    return alert_word(total)


# ---- the writer ----------------------------------------------------------

def ics_text(value):
    """A text value escaped for iCalendar."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def fold(line):
    """One content line folded at 75 octets (never inside a character)."""
    out, current, size, limit = [], "", 0, 75
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            out.append(current)
            current, size, limit = " ", 1, 75
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out)


def calendar_body(lines):
    body = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:" + PRODID]
    body += lines + ["END:VCALENDAR"]
    return "".join(fold(line) + "\r\n" for line in body)


# ---- changing an entry that is there -------------------------------------

def _spans(lines, kind):
    """(first, last) line numbers of every `kind` component, BEGIN and END
    included."""
    spans, start, depth = [], None, 0
    for index, line in enumerate(lines):
        name, _, value = _split(line)
        if name == "BEGIN":
            if start is None and value.strip().upper() == kind:
                start, depth = index, 1
            elif start is not None:
                depth += 1
        elif name == "END" and start is not None:
            depth -= 1
            if depth == 0:
                spans.append((start, index))
                start = None
    return spans


class Entry:
    """The text of one item as logical lines, and the component an errand
    works on: the first `kind` component that is not the changed copy of
    one occurrence (it has no RECURRENCE-ID). ValueError when the text
    holds none."""

    def __init__(self, text, kind):
        self.kind = kind
        self.lines = unfold(text)
        spans = _spans(self.lines, kind)
        self.parts = len(spans)
        for first, last in spans:
            self.first, self.last = first, last
            if "RECURRENCE-ID" not in self.props():
                return
        raise ValueError(kind)

    def own(self):
        """[(line number, NAME, params, value)] of the component's own
        lines (not those of a nested alarm)."""
        found, depth = [], 0
        for index in range(self.first + 1, self.last):
            name, params, value = _split(self.lines[index])
            if name == "BEGIN":
                depth += 1
            elif name == "END":
                depth -= 1
            elif depth == 0 and name:
                found.append((index, name, params, value))
        return found

    def props(self):
        """{NAME: (params, value)}, the first line of each name."""
        found = {}
        for _, name, params, value in self.own():
            found.setdefault(name, (params, value))
        return found

    def count(self, name):
        return sum(1 for row in self.own() if row[1] == name)

    def head(self, name):
        """What stands before the colon of the first line called `name`
        (the name as written, with its parameters); None without one."""
        for index, found, _, _ in self.own():
            if found == name:
                return self.lines[index][:_cut(self.lines[index])]
        return None

    def set(self, name, value, head=None):
        """Give the property `name` this value (already escaped). The
        first line of that name keeps its parameters; a missing one is
        added as `head` (the bare name when left out) after the
        component's own lines, before its alarms."""
        for index, found, _, _ in self.own():
            if found == name:
                line = self.lines[index]
                self.lines[index] = line[:_cut(line)] + ":" + value
                return
        at = self.last
        for index in range(self.first + 1, self.last):
            if _split(self.lines[index])[0] == "BEGIN":
                at = index
                break
        self.lines.insert(at, (head or name) + ":" + value)
        self.last += 1

    def drop(self, *names):
        """Remove the component's own lines of these names."""
        for index in reversed([row[0] for row in self.own() if row[1] in names]):
            del self.lines[index]
            self.last -= 1

    def alarms(self):
        """[(first, last)] line numbers of the alarms inside the component."""
        spans, start, depth = [], None, 0
        for index in range(self.first + 1, self.last):
            name, _, value = _split(self.lines[index])
            if name == "BEGIN":
                if depth == 0 and value.strip().upper() == "VALARM":
                    start = index
                depth += 1
            elif name == "END":
                depth -= 1
                if depth == 0 and start is not None:
                    spans.append((start, index))
                    start = None
        return spans

    def alerts(self):
        """The component's alerts as alert_of() words them."""
        found = []
        for first, last in self.alarms():
            alarm = {}
            for line in self.lines[first + 1:last]:
                name, params, value = _split(line)
                if name:
                    alarm.setdefault(name, (params, value))
            if alert_of(alarm):
                found.append(alert_of(alarm))
        return found

    def alert(self, minutes):
        """Give the component one alert `minutes` before its start in place
        of the alarms it has (None: take them away). (before, after) as an
        errand shows them ("15m, 1d"; "" for none). Nothing is touched when
        both are the same."""
        old = ", ".join(self.alerts())
        new = "" if minutes is None else alert_word(minutes)
        if old != new:
            for first, last in reversed(self.alarms()):
                del self.lines[first:last + 1]
                self.last -= last + 1 - first
            lines = [] if minutes is None else alarm_lines(minutes)
            self.lines[self.last:self.last] = lines
            self.last += len(lines)
        return old, new

    def touch(self, now, bump=False):
        """Mark the component as changed at `now` (a UTC stamp); `bump`
        also counts its SEQUENCE up, as a moved time asks for."""
        self.set("DTSTAMP", now)
        self.set("LAST-MODIFIED", now)
        if bump:
            old = (self.props().get("SEQUENCE", ({}, ""))[1] or "").strip()
            known = old.isdecimal() and len(old) < 10
            self.set("SEQUENCE", str(int(old) + 1 if known else 1))

    def text(self):
        return "".join(fold(line) + "\r\n" for line in self.lines)
