# rooms/hub2/app/cal/calendars.py — the calendars: colour
# categories that every entry belongs to. Rows, slugs, validation, the
# order, showing and hiding, and the stylesheet of their colours.
#
# The slug is derived from the name when a calendar is made (accents
# dropped, lowercase, runs of other characters one dash, at most 38
# characters, a number appended when taken) and never changes; two
# calendars may not carry the same name (compared without case). Colours
# are #rgb or #rrggbb only, so the stylesheet /hub/cal/calendars.css can
# carry nothing else: one class `cal-c<id>` per calendar setting
# --cal-colour. The classes name the row's number,
# not its name, because week.css (linked on every page) imports the sheet
# and it answers without a login. Deleting a calendar takes its entries
# along; the last calendar cannot be deleted.

import re
import unicodedata

from core import db as dbmod

SLUG_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
COLOUR_RE = re.compile(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})")
NAME_MAX = 60
SLUG_BASE_MAX = 38
SLUG_MAX = 40
RESERVED = frozenset({"new", "export", "import", "calendars", "search",
                      "entries", "all"})
DEFAULT_COLOUR = "#888888"
SENTENCES = {
    "name": "Give the calendar a name of 1 to 60 characters.",
    "name_taken": "Another calendar already has that name; pick another.",
    "colour": "Pick a colour.",
    "last": "The last calendar cannot be deleted.",
}


class Invalid(ValueError):
    """A refused calendar form; `field` names the sentence."""

    def __init__(self, field):
        super().__init__(field)
        self.field = field

    def sentence(self):
        return SENTENCES.get(self.field, SENTENCES["name"])


def slug_from_name(name):
    text = "".join(ch for ch in unicodedata.normalize("NFKD", name or "")
                   if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    text = text[:SLUG_BASE_MAX].rstrip("-")
    return text or "calendar"


def clean_name(text):
    text = unicodedata.normalize("NFC", (text or "").strip())
    if not text or len(text) > NAME_MAX or any(
            unicodedata.category(ch) in ("Cc", "Zl", "Zp") for ch in text):
        raise Invalid("name")
    return text


def clean_colour(text):
    text = (text or "").strip().lower()
    if not COLOUR_RE.fullmatch(text):
        raise Invalid("colour")
    return text


def colour_value(colour):
    """`#rgb` written out as `#rrggbb`, which a colour field needs."""
    colour = (colour or "").lower()
    if len(colour) == 4 and colour.startswith("#"):
        return "#" + "".join(ch * 2 for ch in colour[1:])
    return colour if COLOUR_RE.fullmatch(colour) else DEFAULT_COLOUR


def css_class(row):
    """The stylesheet class of a calendar row (or None for an unknown
    calendar: the neutral look)."""
    if row is None:
        return "cal-none"
    return "cal-c%d" % int(row["id"])


# --- reading -----------------------------------------------------------------

def listing(db):
    return db.dicts("SELECT * FROM calendars ORDER BY position, id")


def by_slug(db):
    return {row["slug"]: row for row in listing(db)}


def get(db, slug):
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        return None
    row = db.one("SELECT * FROM calendars WHERE slug = ?", (slug,))
    return None if row is None else dict(row)


def find(db, text):
    """A calendar named by its slug or its name (without case), or None
    (an import's calendar column)."""
    text = (text or "").strip()
    if not text:
        return None
    row = get(db, text.lower())
    if row is not None:
        return row
    for row in listing(db):
        if row["name"].casefold() == text.casefold():
            return row
    return None


def counts(db):
    """slug -> how many events (rows, a series counts once) it holds."""
    return {row["calendar"]: row["n"] for row in db.rows(
        "SELECT calendar, count(*) AS n FROM events GROUP BY calendar")}


# --- writing -----------------------------------------------------------------

def _slug_free_tx(tx, slug):
    if slug in RESERVED:
        return False
    return tx.execute("SELECT 1 FROM calendars WHERE slug = ?",
                      (slug,)).fetchone() is None


def _unique_slug_tx(tx, base):
    if _slug_free_tx(tx, base):
        return base
    number = 2
    while True:
        suffix = "-%d" % number
        candidate = base[:SLUG_MAX - len(suffix)].rstrip("-") + suffix
        if _slug_free_tx(tx, candidate):
            return candidate
        number += 1


def _name_taken_tx(tx, name, except_slug=None):
    for row in tx.execute("SELECT slug, name FROM calendars").fetchall():
        if row["slug"] != except_slug and \
                row["name"].casefold() == name.casefold():
            return True
    return False


def create(db, name, colour, now):
    """A new calendar at the end of the order; returns its slug."""
    name = clean_name(name)
    colour = clean_colour(colour)
    with db.write() as tx:
        if _name_taken_tx(tx, name):
            raise Invalid("name_taken")
        slug = _unique_slug_tx(tx, slug_from_name(name))
        position = tx.execute("SELECT coalesce(max(position), 0) + 1 FROM "
                              "calendars").fetchone()[0]
        tx.execute("INSERT INTO calendars (slug, name, colour, position, "
                   "created) VALUES (?, ?, ?, ?, ?)",
                   (slug, name, colour, position, dbmod.utc_now_text(now)))
    return slug


def edit(db, slug, name, colour):
    name = clean_name(name)
    colour = clean_colour(colour)
    with db.write() as tx:
        if _name_taken_tx(tx, name, except_slug=slug):
            raise Invalid("name_taken")
        tx.execute("UPDATE calendars SET name = ?, colour = ? WHERE slug = ?",
                   (name, colour, slug))


def set_hidden(db, slug, hidden):
    with db.write() as tx:
        tx.execute("UPDATE calendars SET hidden = ? WHERE slug = ?",
                   (1 if hidden else 0, slug))


def move(db, slug, step):
    """Swap the calendar with its neighbour above (step -1) or below (+1);
    the positions are renumbered 1..n on the way, so ties never stick."""
    with db.write() as tx:
        order = [row["slug"] for row in tx.execute(
            "SELECT slug FROM calendars ORDER BY position, id").fetchall()]
        if slug not in order:
            return False
        index = order.index(slug)
        other = index + step
        if 0 <= other < len(order):
            order[index], order[other] = order[other], order[index]
        for position, name in enumerate(order, 1):
            tx.execute("UPDATE calendars SET position = ? WHERE slug = ?",
                       (position, name))
    return True


def delete(db, slug):
    """Remove a calendar and its entries (and their exceptions)."""
    with db.write() as tx:
        total = tx.execute("SELECT count(*) FROM calendars").fetchone()[0]
        if total <= 1:
            raise Invalid("last")
        tx.execute("DELETE FROM calendars WHERE slug = ?", (slug,))
    db.checkpoint()


# --- the stylesheet -------------------------------------------------------------

def css(db):
    """One class per calendar from the stored, validated colours."""
    lines = ["/* hub: the calendars' colours, rendered from the calendars "
             "table */",
             ".cal-none { --cal-colour: %s; }" % DEFAULT_COLOUR]
    for row in listing(db):
        if COLOUR_RE.fullmatch(row["colour"]):
            lines.append(".%s { --cal-colour: %s; }"
                         % (css_class(row), row["colour"]))
    return "\n".join(lines) + "\n"
