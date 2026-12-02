# rooms/butler/app/rooms/bookspick.py — which release of a book the butler
# takes by itself, and how the rows of a live search are listed
# (rooms/books.py, rooms/bookstake.py).
#
# The butler judges a release by its name alone (rooms/booksname.py says
# when a name is plainly the book, and why the room's own approval is not
# enough). Among the plain releases the one with the fewest other words is
# taken, then a torrent somebody seeds before one nobody is known to seed
# (a Usenet release needs no seeder and never stands behind for that),
# then epub before pdf, then the room's own order. A torrent the indexers
# list with no seeder at all is never taken: nobody has it, and its
# download would stand at nothing for ever. When none is plain, or every
# plain one is such a torrent, the butler takes nothing and a person
# chooses from the list.
#
# The room searches the indexers with the book's whole title, subtitle
# included ("A Title; or, The Other Name"), and most releases of such a
# book are named by its main title alone: the room's search then offers
# next to nothing. So for a title with a subtitle the room's free search
# is asked a second time, with the main title and the author's surname
# (rooms/bookswide.py), and what it finds beyond the room's own rows is
# listed behind them, marked "wide". The room has not judged such a row,
# so the butler takes one by itself only when its name is plainly the
# book, says epub or pdf in so many letters (a wide search also brings
# audio books and comics) and is not marked as another language; a list
# calls such a row "ok" by the same rule, and says in "not_plain" what
# speaks against one.
#
# The room's search rows carry no seeders. The indexers room lists the
# same torrents with them, so the list asks there once (rooms/indexers.py:
# seeders) and joins by the release's name, lower case with its spaces
# squeezed. Nothing here changes anything in a room; a release's download
# address goes only into a handle's payload, never into a view.

from core import shape

from rooms import booksparts as parts
from rooms import bookswords as say
from rooms import indexers
from rooms.booksname import CUT, LANGUAGE, judge, known, words

QUERY = 120                             # the longest question put to the indexers


# -- seeders ------------------------------------------------------------------------

def _name(row):
    title = row.get("title")
    return " ".join(title.lower().split()) if isinstance(title, str) else ""


def torrent(row):
    return str(row.get("protocol") or "").lower() == "torrent"


def short(book):
    """The words of the second search for a book whose title carries a
    subtitle: its main title and the author's surname; None for a title
    without one (the room's own search asked for the same words then)."""
    title = book.get("title")
    main = CUT.split(title.strip(), maxsplit=1)[0].strip() \
        if isinstance(title, str) else ""
    if not words(main) or words(main) == words(title):
        return None
    author = book.get("author") if isinstance(book.get("author"), dict) else {}
    name, sort = author.get("authorName"), author.get("sortName")
    surname = sort.split(",")[0] if isinstance(sort, str) and "," in sort \
        else (name.split() or [""])[-1] if isinstance(name, str) else ""
    return shape.clean(("%s %s" % (main, surname)).strip(), QUERY)


def bare(book):
    """The words of the search by the title alone: the book's main title,
    or None when it has none."""
    title = book.get("title")
    main = CUT.split(title.strip(), maxsplit=1)[0].strip() \
        if isinstance(title, str) else ""
    return shape.clean(main, QUERY) if words(main) else None


def seeds(app, book, rows):
    """{a release's name, lower case with its spaces squeezed: its seeders}
    as the indexers room lists them for this book; {} when `rows` hold no
    torrent, the book has no title or the indexers do not answer."""
    title = shape.clean(book.get("title"), QUERY)
    if not title or not any(torrent(row) for row in rows):
        return {}
    author = shape.clean(shape.field(book, "author", "authorName"), QUERY) or ""
    # by the short title when there is one: releases are named by it
    return indexers.seeders(app, short(book)
                            or ("%s %s" % (author, title)).strip()[:QUERY])


def seeders_of(row, found):
    """How many seeders a torrent row has: the room's own count when it
    gives one, else what the indexers room lists for a release of the same
    name (`found`: seeds()); None when neither says."""
    own = shape.whole(row.get("seeders"))
    return own if own is not None else shape.whole(found.get(_name(row)))


def unseeded(row, found):
    """True for a torrent that no indexer is known to list a seeder for."""
    return torrent(row) and not seeders_of(row, found)


def dead(row, found):
    """True for a torrent the indexers list with no seeder at all. One
    that nothing is known about is not dead."""
    return torrent(row) and seeders_of(row, found) == 0


def wide_doubt(row, names):
    """What speaks against a row of the second search (see the top) beside
    its name: it is marked as another language than the book's, or its
    name does not say epub or pdf. None when neither holds."""
    spoken = words(row.get("language"))
    if (spoken and names.language is not None
            and LANGUAGE.get(spoken[0]) not in (None, names.language)):
        return say.OTHER_LANGUAGE
    if parts.release_format(row.get("title")) not in parts.BESIDE:
        return say.NO_FORMAT
    return None


def wide_fit(row, names):
    """True for a row of the second search that the butler may take by
    itself as far as wide_doubt() goes."""
    return wide_doubt(row, names) is None


# -- the order and the pick ---------------------------------------------------------

def tier(row):
    """A release's format as the Read room takes it: one it shows first
    (epub before pdf), then a name without a format, then the rest."""
    fmt = parts.release_format(row.get("title"))
    if fmt in parts.SHOWN:
        return (0, parts.SHOWN.index(fmt))
    return (1, 0) if fmt is None else (2, 0)


def order(row, names, found):
    """Where a row stands in the list: approved ones first, among them the
    plain ones, then the fewer other words, then a torrent with seeders
    before one with none, then the format; the room's own order decides
    the rest."""
    count, doubt = judge(row, names)
    doubt = doubt or (row.get("wide") and wide_doubt(row, names))
    return (not (row.get("approved") or row.get("wide")), bool(doubt),
            count, unseeded(row, found), tier(row))


def payload(row, ident):
    """What a handle keeps for a grab (POST /queue/grab); `bookId` also
    marks which book the release was listed for."""
    return {"guid": row.get("guid"), "title": row.get("title"),
            "nzbUrl": row.get("nzbUrl"), "size": row.get("size"),
            "indexerId": row.get("indexerId"), "protocol": row.get("protocol"),
            "bookId": ident}


def _formats(rows):
    found = []
    for row in rows:
        fmt = parts.release_format(row.get("title"))
        if fmt and fmt not in found:
            found.append(fmt)
    return ", ".join(found) or "a format"


def pick(rows, refused, names, passed=(), ask=None):
    """(the release to grab, how many other words its name has), or (None,
    the note that says why not). Looked at are the approved releases, and
    the rows of the second search that wide_fit() holds for, that are not
    blocklisted (`refused`: their names in lower case) and not passed over
    (`passed`: their ids) and that the Read room shows or that name no
    format; taken is the plain one (judge) that stands first by the order
    at the top of this file, and never a torrent without any seeder.
    `ask()` gives the seeders (seeds()); it is called only when a plain row
    is a torrent."""
    approved = [row for row in rows if row.get("approved")
                or (row.get("wide") and wide_fit(row, names))]
    fit = [row for row in approved if row.get("guid") not in passed
           and (shape.clean(row.get("title"), 300) or "").lower() not in refused]
    shown = [row for row in fit if tier(row)[0] < 2]
    read = [(row, judge(row, names)[0]) for row in shown
            if judge(row, names)[1] is None]
    if read:
        found = ask() if ask is not None and any(
            torrent(row) for row, _ in read) else {}
        read = [(row, number) for row, number in read if not dead(row, found)]
        if not read:
            return None, say.UNSEEDED
        count = min(number for _, number in read)
        same = sorted((row for row, number in read if number == count),
                      key=lambda row: (unseeded(row, found), tier(row)))
        return same[0], count
    if shown:                           # the last sentence
        return None, say.NOT_PLAIN + (say.NO_AUTHOR_NOTE if any(
            judge(row, names)[1] == say.NO_AUTHOR for row in shown) else "")
    if not rows:
        return None, parts.NOTHING
    wide = sum(1 for row in rows if row.get("wide"))
    more = say.WIDE_LEFT % wide if wide else ""
    if any(tier(row)[0] < 2 for row in approved):
        return None, say.SHOWN_GONE + (
            " What is left is offered as %s, which the Read room cannot show."
            % _formats(fit) if fit else "") + more
    if fit:
        return None, parts.ONLY_UNSHOWN % _formats(fit) + more
    return None, parts.NONE_APPROVED + more


# -- the list -----------------------------------------------------------------------

def release_view(app, room, row, ident, names, found):
    fmt = parts.release_format(row.get("title"))
    count, doubt = judge(row, names)
    view = {"release": app.handles.put(room, payload(row, ident)),
            "title": parts.said(row.get("title"), 160),
            "format": fmt, "size": shape.size(row.get("size")),
            "from": parts.said(row.get("indexerName"), 60),
            "via": parts.said(row.get("protocol"), 20),
            "language": parts.said(row.get("language"), 20),
            "other_words": count or None, "not_plain": doubt,
            "ok": bool(row.get("approved"))}
    if row.get("wide"):                 # the room has not judged it: the butler's own word
        doubt = doubt or wide_doubt(row, names)     # ... by the rule of its own pick
        view.update({"wide": True, "ok": doubt is None, "not_plain": doubt})
    if torrent(row):
        view["seeders"] = seeders_of(row, found)
    if not view["ok"] and not row.get("wide"):
        view["why_not"] = parts.said(row.get("rejection"), 200)
    if fmt and fmt not in parts.SHOWN:
        view["shows_in_read"] = False
    return {key: value for key, value in view.items() if value is not None}


def listed(app, room, book, ident, rows, cap, also=()):
    """The answer of books.releases for the rows of a live search: the
    first `cap` in the pick's order, each behind a handle, and the lines
    for its note that say what "other_words", "not_plain" and "seeders"
    are. `also`: the other spellings of the author (bookskept.also)."""
    names, found = known(book, also), seeds(app, book, rows)
    rows = sorted(rows, key=lambda row: order(row, names, found))
    shown = [release_view(app, room, row, ident, names, found)
             for row in rows[:cap]]
    out, more = {"releases": shown, "found": len(rows)}, ""
    if len(rows) > len(shown):
        out["shown"] = len(shown)
        more += say.CUT % (len(shown), len(rows))
    wide = sum(1 for row in rows if row.get("wide"))
    if wide:
        out["wide"] = wide
        more += say.WIDE_NOTE
    if any("other_words" in view or "not_plain" in view for view in shown):
        more += say.WORDS_NOTE
    if also:
        more += say.ALSO_LISTED % also[0]
    if (any(view.get("not_plain") == say.NO_AUTHOR for view in shown)
            and not any(view["ok"] and "not_plain" not in view for view in shown)):
        more += say.NO_AUTHOR_NOTE      # nothing the butler would take, and maybe for that
    if any(torrent(row) for row in rows[:cap]):
        more += (say.SEEDERS_NOTE if any("seeders" in view for view in shown)
                 else say.SEEDERS_NONE)
    return out, more
