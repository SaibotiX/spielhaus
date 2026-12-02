# rooms/hub2/app/dump/checks.py — the checks every value of a plan passes,
# whoever proposed it: the rule, the user's review form or a client's
# proposal (dump/plan.py). A folder path is a list of folder names under
# the files feature's own name rules, at most eight levels; a name keeps
# the real file's ending (whatever ending a proposal carries is cut off);
# a date is a real day between 2000 and 2100 with HH:MM times, the end
# after the start.
# Whatever fails is refused with one sentence, never stored.

import datetime
import re

from files import documents, filetypes, folders

SEPARATOR = folders.SEPARATOR
DEPTH_MAX = folders.DEPTH_MAX
PATH_TEXT_MAX = 1000
DATES_MAX = 50
YEARS = (2000, 2100)
DATE_TITLE_MAX = 200
PLACE_MAX = 200
REASON_MAX = 500

_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# Endings a proposed name may carry that are cut off (the real one stays).
_ENDINGS = frozenset(filetypes.LABELS) | frozenset((
    "exe", "bat", "cmd", "com", "scr", "sh", "ps1", "vbs", "js", "jar",
    "apk", "dmg", "iso", "msi", "htm", "xhtml", "svg", "xml", "ics", "jpeg",
    "gif", "webp", "heic", "tif", "tiff", "bmp", "rtf", "mp3", "mp4",
    "mov", "wav", "msg", "eml", "odg", "pages", "key", "numbers", "lnk"))


class Invalid(ValueError):
    """A refused value; `sentence` is for the user."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


# --- folders ---------------------------------------------------------------------

def folder_names(text):
    """The cleaned folder names of a typed or proposed path ("A / B",
    "A/B"); [] for the top. Invalid for a refused name or a ninth level."""
    if not isinstance(text, str):
        raise Invalid("The folder is not text.")
    if len(text) > PATH_TEXT_MAX:
        raise Invalid("A folder path may be at most 1,000 characters.")
    parts = [part for part in text.replace("\\", "/").split("/")
             if part.strip()]
    names = []
    for part in parts:
        try:
            names.append(folders.clean_name(part))
        except folders.Invalid as refused:
            raise Invalid(refused.sentence) from None
    if len(names) > DEPTH_MAX:
        raise Invalid(folders.SENTENCES["deep"])
    return names


def folder_text(names):
    return SEPARATOR.join(names)


def pile_names(path):
    """The folder names of a file's place inside the pile ("A/B/",
    a zip member's directories or a browser's relative path): control
    characters gone, each part cut to 80 characters, empty, "." and ".."
    parts and names the folder rules refuse dropped. Never refuses: a
    hostile path only loses parts, and it never becomes a server path."""
    kept = []
    for part in str(path or "").replace("\\", "/").split("/"):
        part = " ".join(_CONTROL.sub("", part).split())[:folders.NAME_MAX]
        part = part.strip()
        if not part or part in (".", ".."):
            continue
        try:
            kept.append(folders.clean_name(part))
        except folders.Invalid:
            continue
    return kept


def file_name(name):
    """A file's own name from the client: its last path part, control
    characters gone, at most 200 characters; "file" when nothing is left."""
    last = re.split(r"[/\\]", str(name or ""))[-1]
    last = " ".join(_CONTROL.sub("", last).split())[:200].strip()
    return last if last not in ("", ".", "..") else "file"


# --- names -----------------------------------------------------------------------

def title(text, ext):
    """(title, notes): a proposed or typed name as the file's title, the
    ending kept from the real file (`ext`). A slash becomes a space and a
    name's own ending is cut off; Invalid when nothing usable is left."""
    if not isinstance(text, str):
        raise Invalid("The name is not text.")
    notes = []
    if "/" in text or "\\" in text:
        text = text.replace("/", " ").replace("\\", " ")
        notes.append("A slash in the name was replaced by a space.")
    text = " ".join(_CONTROL.sub("", text).split())
    stem, dot, ending = text.rpartition(".")
    if dot and stem.strip() and ending.lower() in _ENDINGS:
        if ending.lower() != ext:
            notes.append("The name's ending .%s was dropped; the file "
                         "stays .%s." % (ending.lower()[:10], ext))
        text = stem.strip()
    cleaned = documents.clean_title(text)
    if cleaned is None:
        raise Invalid("A name must be 1 to 200 characters.")
    return cleaned, notes


# --- dates -----------------------------------------------------------------------

def day(text):
    """A real day between 2000 and 2100 from "YYYY-MM-DD"; Invalid."""
    if not isinstance(text, str) or not _DAY.fullmatch(text.strip()):
        raise Invalid("A date must look like 2030-05-20.")
    try:
        value = datetime.date.fromisoformat(text.strip())
    except ValueError:
        raise Invalid("%s is not a real day." % text.strip()) from None
    if not YEARS[0] <= value.year <= YEARS[1]:
        raise Invalid("A date must lie between 2000 and 2100.")
    return value.isoformat()


def clock(text):
    """"HH:MM" or "" (no time); Invalid."""
    if text is None:
        return ""
    if not isinstance(text, str):
        raise Invalid("A time must look like 09:30.")
    text = text.strip()
    if text and not _TIME.fullmatch(text):
        raise Invalid("A time must look like 09:30.")
    return text


def one_line(text, limit, what):
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise Invalid("The %s is not text." % what)
    text = " ".join(_CONTROL.sub(" ", text).split())
    if len(text) > limit:
        raise Invalid("The %s may be at most %d characters." % (what, limit))
    return text


def date_row(given):
    """A found date ({title, date, start, end, place}) as stored values
    {title, day, start, end, place}; Invalid with one sentence."""
    if not isinstance(given, dict):
        raise Invalid("A date entry is not an object.")
    name = one_line(given.get("title"), DATE_TITLE_MAX, "entry's title")
    if not name:
        raise Invalid("An entry needs a title.")
    when = day(given.get("date", given.get("day")))
    start = clock(given.get("start"))
    end = clock(given.get("end"))
    if end and not start:
        raise Invalid("An entry with an end time needs a start time.")
    if start and end and end <= start:
        raise Invalid("An entry's end must come after its start.")
    place = one_line(given.get("place"), PLACE_MAX, "place")
    return {"title": name, "day": when, "start": start, "end": end,
            "place": place}
