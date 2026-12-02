# rooms/hub2/app/cal/icstext.py — the iCalendar text itself: escaping,
# folding and unfolding, content lines, components, and the date and time
# values the importer reads. Lenient on reading (unknown properties and
# components are kept but not used, LF endings and malformed lines are
# taken as they come), exact on writing (CRLF, folded at 75 octets, never
# inside a UTF-8 sequence).

import datetime
import re

from core import timeutil

FOLD_OCTETS = 75
MAX_DEPTH = 6
MAX_COMPONENTS = 20000
_NAME_RE = re.compile(r"[A-Za-z0-9-]+")
_TZ_TAIL_RE = re.compile(r"([A-Za-z_]+/[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)?)$")


class IcsError(ValueError):
    """A text that is not an iCalendar file the hub can read."""


def clean_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in text
                   if ch in "\n\t" or not (ord(ch) < 32 or ord(ch) == 127))


def escape(text):
    """RFC 5545 TEXT escaping: backslash, semicolon, comma, newline."""
    text = clean_text(text)
    return (text.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def unescape(text):
    out, index = [], 0
    while index < len(text):
        ch = text[index]
        if ch == "\\" and index + 1 < len(text):
            nxt = text[index + 1]
            out.append("\n" if nxt in "nN" else nxt)
            index += 2
            continue
        out.append(ch)
        index += 1
    return "".join(out)


def fold(line):
    """One logical line folded at 75 octets (CRLF and a space)."""
    parts, current, size = [], [], 0
    for ch in line:
        width = len(ch.encode("utf-8"))
        if size + width > FOLD_OCTETS:
            parts.append("".join(current))
            current, size = [" "], 1
        current.append(ch)
        size += width
    parts.append("".join(current))
    return "\r\n".join(parts)


def serialise(lines):
    return "".join(fold(line) + "\r\n" for line in lines)


def unfold(text):
    """[(physical line number, logical line)] of a text: a line that
    starts with a space or a tab continues the one before."""
    lines = []
    for number, raw in enumerate(text.replace("\r\n", "\n")
                                 .replace("\r", "\n").split("\n"), 1):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1][1] += raw[1:]
        elif raw.strip():
            lines.append([number, raw])
    return [(number, line) for number, line in lines]


class Prop:
    __slots__ = ("name", "params", "value")

    def __init__(self, name, params, value):
        self.name = name
        self.params = params            # upper-case name -> list of values
        self.value = value              # the raw (escaped) value

    def param(self, name):
        values = self.params.get(name)
        return values[0] if values else None

    def text(self):
        return unescape(self.value)


class Component:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.props = []
        self.children = []

    def first(self, name):
        for prop in self.props:
            if prop.name == name:
                return prop
        return None

    def all(self, name):
        return [prop for prop in self.props if prop.name == name]

    def text(self, name, default=""):
        prop = self.first(name)
        return default if prop is None else prop.text()

    def walk(self, name):
        """Every component called `name` below this one, in order."""
        for child in self.children:
            if child.name == name:
                yield child
            yield from child.walk(name)


def parse_line(line):
    """A Prop from one logical line, or None when it is malformed."""
    match = re.match(r"([A-Za-z0-9-]+)((?:;[^:]*)?):(.*)\Z", line, re.S)
    if match is None:
        return None
    name, raw_params, value = match.groups()
    params = {}
    for part in re.findall(r';([A-Za-z0-9-]+)=((?:"[^"]*"|[^;"])*)',
                           raw_params):
        key, text = part
        values = [v[1:-1] if v.startswith('"') and v.endswith('"') else v
                  for v in re.findall(r'"[^"]*"|[^,]+', text)]
        params.setdefault(key.upper(), []).extend(values)
    return Prop(name.upper(), params, value)


def parse(text):
    """The root of a text's components (its children are the top-level
    components, normally one VCALENDAR). Raises IcsError."""
    root = Component("", 0)
    stack = [root]
    count = 0
    for number, line in unfold(text):
        prop = parse_line(line)
        if prop is None:
            continue
        if prop.name == "BEGIN":
            count += 1
            if len(stack) > MAX_DEPTH or count > MAX_COMPONENTS:
                raise IcsError("The file has too many or too deep parts.")
            child = Component(prop.value.strip().upper(), number)
            stack[-1].children.append(child)
            stack.append(child)
        elif prop.name == "END":
            if len(stack) < 2 or stack[-1].name != prop.value.strip().upper():
                raise IcsError("The file's BEGIN and END lines do not pair "
                               "up.")
            stack.pop()
        else:
            stack[-1].props.append(prop)
    if len(stack) != 1:
        raise IcsError("The file ends inside an event.")
    return root


# --- values --------------------------------------------------------------------

class Zones:
    """The hub's zone and a file's VTIMEZONE hints: turns DATE and
    DATE-TIME values into local dates and naive local datetimes."""

    def __init__(self, tz, root):
        self.tz = timeutil.zone(tz)
        self.hints = {}
        for vtz in root.walk("VTIMEZONE"):
            tzid = vtz.text("TZID")
            if tzid:
                self.hints[tzid] = vtz.text("X-LIC-LOCATION")

    def zone_for(self, tzid):
        candidates = [tzid, tzid.lstrip("/"), self.hints.get(tzid, "")]
        tail = _TZ_TAIL_RE.search(tzid)
        if tail:
            candidates.append(tail.group(1))
        for name in candidates:
            found = timeutil.known_zone(name) if name else None
            if found is not None:
                return found
        return self.tz

    def value(self, text, tzid=None, is_date=False):
        """A date (DATE) or a naive local datetime in the hub's zone;
        raises ValueError."""
        text = text.strip()
        if is_date or len(text) == 8:
            return timeutil.parse_ical_date(text)
        if text.endswith("Z"):
            instant = timeutil.parse_ical_utc(text)
            return instant.astimezone(self.tz).replace(tzinfo=None)
        wall = timeutil.parse_ical_local(text)
        if tzid:
            zone = self.zone_for(tzid)
            if zone is not self.tz:
                instant = timeutil.local_naive_to_utc(wall, zone)
                return instant.astimezone(self.tz).replace(tzinfo=None)
        return wall

    def prop(self, prop):
        """The value of a DATE or DATE-TIME property (None for None)."""
        if prop is None:
            return None
        return self.value(prop.value, prop.param("TZID"),
                          prop.param("VALUE") == "DATE")

    def many(self, prop):
        """The values of a list property (EXDATE)."""
        return [self.value(part, prop.param("TZID"),
                           prop.param("VALUE") == "DATE")
                for part in prop.value.split(",") if part.strip()]


def write_value(value, tz_name):
    """(params, text) of a date or naive local datetime: VALUE=DATE, UTC
    when the zone is UTC, else TZID=<zone> with the wall time."""
    if not isinstance(value, datetime.datetime):
        return [("VALUE", "DATE")], timeutil.ical_date(value)
    if tz_name == "UTC":
        return [], value.strftime("%Y%m%dT%H%M%SZ")
    return [("TZID", tz_name)], value.strftime("%Y%m%dT%H%M%S")


def line(name, value, params=()):
    """`NAME;P=v:value` for an already formatted value."""
    if not _NAME_RE.fullmatch(name) or "\n" in value or "\r" in value:
        raise IcsError("not a writable property")
    head = name + "".join(";%s=%s" % (key, val) for key, val in params)
    return head + ":" + value
