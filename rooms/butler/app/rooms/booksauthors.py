# rooms/butler/app/rooms/booksauthors.py — the authors of the books room
# (Bindery): the list of them (books.authors) and taking one out that has
# no book left (books.delete with "author"). Part of the care errands of
# rooms/bookscare.py, which lists both; nothing registers this module.
#
# The room adds a book together with its author and keeps the author when
# the book is deleted. So an author stays behind for every book that was
# wanted once and deleted again, and nothing but these errands takes it out.
# books.add says in "author_added" whether the author came in with the book
# (ids() is read before the add), so whoever takes the book out again knows
# whether the author is theirs to take out too.
# An author leaves the room only while it has no book there: then no file
# is at stake (the room is asked to delete the list's row and no file), and
# the errand still takes the second look of core/sure.py, because the row
# is the user's when the user put it there. An author's folder in the
# library is never touched here; rooms/bookscare.py removes it with the
# author's last book when it is empty.

from core import client as clientmod
from core import shape, sure
from core.opkit import Refused

from rooms import booksparts as parts
from rooms import booksroom as room

ROOM = room.ROOM
STORE = room.STORE
MAX_ID = room.MAX_ID
LISTED = 60
PAGES, PAGE = 4, 500
NO_SUCH = ("The books room has no such author; `butler books.authors` lists "
           "them with their ids.")
LEFT = ("The book's author (author %d) has no other book in the room now. If "
        "the author was added only for this book (books.add said "
        "\"author_added\": true then), `butler books.delete '{\"author\": "
        "%d}'` takes the author out of the room's list too (two calls); an "
        "author the user follows stays.")


def _books(app, ident):
    """How many books the room has of an author (the ones it keeps out of
    its lists count too), and the first of them by title."""
    page = clientmod.as_dict(STORE.get(app, "/book", {
        "authorId": ident, "includeExcluded": "true", "limit": 20}))
    rows = [row for row in parts.items(page) if row.get("authorId") in (ident, None)]
    total = shape.whole(page.get("total"), len(rows))
    return max(total, len(rows)), [parts.said(row.get("title"), 120) or "a book"
                                   for row in rows[:5]]


def ids(app):
    """The ids of every author the room keeps; None when the room cannot be
    asked. books.add reads them before it adds a book, to say whether the
    author came in with it."""
    found, offset = set(), 0
    try:
        for _ in range(PAGES):
            page = clientmod.as_dict(STORE.get(app, "/author", {
                "limit": PAGE, "offset": offset}))
            rows = parts.items(page)
            found.update(row.get("id") for row in rows)
            offset += PAGE
            if not rows or offset >= shape.whole(page.get("total"), 0):
                break
    except Refused:
        return None
    return found


def left(app, book):
    """The hint after a book was deleted: its author has no other book in
    the room and can be taken out too. None when the author has one, or
    when the room cannot be asked (the delete itself is done by then)."""
    ident = book.get("authorId")
    if type(ident) is not int:
        return None
    try:
        count, _titles = _books(app, ident)
    except Refused:
        return None
    return LEFT % (ident, ident) if count == 0 else None


def _author(app, ident):
    client = STORE.client(app)
    answer = client.request("GET", STORE.api + "/author/%d" % ident, also=(404,))
    found = clientmod.as_dict(client.value(answer)) if answer.status != 404 else {}
    if found.get("id") != ident:
        raise Refused("unknown", NO_SUCH, 404)
    return found


def listed(ctx):
    app = ctx.app
    query = ctx.args.text("q", 120, required=False).strip().lower()
    rows, offset = [], 0
    for _ in range(PAGES):
        page = clientmod.as_dict(STORE.get(app, "/author", {"limit": PAGE,
                                                            "offset": offset}))
        items = parts.items(page)
        rows += items
        offset += PAGE
        if not items or offset >= shape.whole(page.get("total"), 0):
            break
    found = []
    for row in rows:
        name = parts.said(row.get("authorName"), 120) or ""
        if type(row.get("id")) is not int or (query and query not in name.lower()):
            continue
        item = {"author": row["id"], "name": name,
                "books": shape.whole(shape.field(row, "statistics", "bookCount")),
                "have": shape.whole(shape.field(row, "statistics",
                                                "availableBookCount")),
                "followed": bool(row.get("monitored"))}
        found.append({key: value for key, value in item.items()
                      if value is not None})
    found.sort(key=lambda item: item["name"].lower())
    out = shape.listing("authors", found, LISTED)
    out["count"] = len(found)
    return out


def delete(ctx):
    app = ctx.app
    ident = ctx.args.whole("author", 1, MAX_ID)
    if ctx.args.has("id") or ctx.args.has("keep"):
        raise Refused("bad_args", "books.delete takes “id” (a book, with "
                      "“keep” when only its file is to go) or “author” (an "
                      "author without a book), not both; see `butler help "
                      "books.delete`.")
    author = _author(app, ident)
    count, titles = _books(app, ident)
    if count:
        raise Refused("has_books", "This author has %d book%s in the room "
                      "(%s%s), and an author leaves the room only when no "
                      "book of it is left: nothing was deleted. `butler "
                      "books.delete` with a book's \"id\" deletes a book; "
                      "`butler books.list` shows them."
                      % (count, "" if count == 1 else "s", "; ".join(titles),
                         " ..." if count > len(titles) else ""), 409)
    name = parts.said(author.get("authorName"), 120) or "an author"
    would = [sure.what(
        "author", name, books=0, followed=bool(author.get("monitored")) or None,
        then="the author leaves the room's list. It has no book there, so no "
             "file is deleted and no folder is touched"
             + ("; the room follows this author for new books, and that ends "
                "with it" if author.get("monitored") else ""))]

    def do():
        fresh, _titles = _books(app, ident)     # a book added since stays the user's
        if fresh:
            raise Refused("has_books", "The author has a book in the room "
                          "now, so nothing was deleted.", 409)
        STORE.delete(app, "/author/%d" % ident, also=(404,))
        return {"did": ["deleted: the author (it had no book in the room)"],
                "note": "No file was touched. `butler books.find` and `butler "
                        "books.add` bring a book of this author in again, "
                        "and the author with it."}

    target = "author:%d:%s" % (ident, bool(author.get("monitored")))
    return sure.confirm(ctx, target, would, do)
