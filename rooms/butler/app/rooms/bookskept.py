# rooms/butler/app/rooms/bookskept.py — what the butler remembers about a
# book of the books room (Bindery) between two calls, and what a status's
# hint and a check's sentence say because of it. No errand lives here and
# nothing here talks to a room (rooms/booksroom.py does).
#
# Four things are kept in the butler's own head for two hours and
# forgotten by a restart (the hints then name the retry again, whose note
# says the same once more):
#   by_hand   the last search offered releases and the butler took none of
#             them by itself: a further search would end the same;
#   nothing   the last search found that the indexers offer nothing at all
#             for the book. The add's note, the retry's note, the hint and
#             the first check then say to tell the user, not books.retry,
#             which would find the same nothing and only spend a try;
#   other     the last search found no row by the one way the book keeps
#             to, while the other way had some: there is nothing to take
#             by hand then, and a further search would end the same (the hint
#             and the check do not send the reader to the list, to grab the
#             way that was ruled out);
#   ended     the butler itself took a download of the book out and has
#             handed the room no release since.
# One thing is kept for as long as the butler runs (also): the spelling of
# the author's name that books.find showed for a book, when the room filed
# the author under another one. The room takes an author's name from its
# own source, which may write it as another language does; without the
# other spelling the pick's check for the author's surname would fail for
# every release, the ones spelled as the find showed it among them.
# One thing is kept by the tally, in its file (core/tallyway.py): the way a
# book was wanted by. For a user who names the way (Usenet only, torrents
# only), books.add and books.retry take "via", the butler's pick keeps to
# that way at every later retry (way), and books.add with "search": false
# wants the book and picks nothing.

from core import tally

from core import shape

from rooms import booksparts as parts
from rooms import bookswords as say
from rooms.booksname import words
from rooms.clientparts import VIA

ROOM = "books"
ANY = "any"                             # "via": both ways again
REMEMBERED = 500                        # books per thing kept in the head
_ASK = object()                         # other(): only asked, nothing written


def key(ident):
    """A book's name in the tally."""
    return "book:%d" % ident


def _recent(app, name, ident, now):
    """True when `name` was written down for this book less than two hours
    ago; with `now` (True or False) that is written down first."""
    kept = app.client("books-" + name, dict)        # a book's id -> when
    if now is not None:
        kept.pop(ident, None)
        if now:
            while len(kept) >= REMEMBERED:
                kept.pop(next(iter(kept)), None)
            kept[ident] = app.clock()
    return 0 <= app.clock() - kept.get(ident, -tally.RECENT) < tally.RECENT


def by_hand(app, ident, now=None):
    """True when the last search for this book, less than two hours ago,
    offered releases and the butler took none of them by itself: a further
    search would end the same, so the hints send the reader to the list.
    With `now` (True or False) that is written down first."""
    return _recent(app, "by-hand", ident, now)


def nothing(app, ident, now=None):
    """True when the last search for this book, less than two hours ago,
    found that the indexers offer nothing for it: a further search would
    find the same, so no hint names one. With `now` that is written down
    first."""
    return _recent(app, "nothing", ident, now)


def unsure(app, ident, now=None):
    """True when the last search for this book found nothing while the
    butler's second search was not answered: whether the indexers offer
    the book is not known then. With `now` that is written down first."""
    return _recent(app, "unsure", ident, now)


def ended(app, ident, now=None):
    """True when the butler itself took a download of this book out and
    has handed the room no release since: the grab the room's history
    still names as its newest event is then not on its way. With `now`
    (True or False) that is written down first."""
    kept = app.client("books-ended", dict)          # a book's id -> True
    if now is not None:
        kept.pop(ident, None)
        if now:
            while len(kept) >= REMEMBERED:
                kept.pop(next(iter(kept)), None)
            kept[ident] = True
    return ident in kept


def also(app, ident, book=None, found=None):
    """The other spellings of a book's author that a release may carry:
    (the name books.find showed,) when the room files the author under
    another one, else (). With `book` (the room's answer for the book) and
    `found` (the name behind the find's handle) that is written down
    first: two names that differ only by accents or case are one, and a
    find that shows the room's own spelling leaves what was known."""
    kept = app.client("books-also", dict)           # a book's id -> the name as found
    if book is not None:
        found = parts.said(found, 120)
        filed = shape.field(book, "author", "authorName")
        if words(found) and words(filed) and words(found) != words(filed):
            kept.pop(ident, None)
            while len(kept) >= REMEMBERED:
                kept.pop(next(iter(kept)), None)
            kept[ident] = found
    return (kept[ident],) if ident in kept else ()


def way(app, ident):
    """The way a book was wanted by: "usenet" or "torrent" (the butler's
    pick keeps to it), True (wanted with "search": false and no way named:
    the butler picks nothing until it is told one) or False (both ways)."""
    return app.tally.way(ROOM, key(ident)) if type(ident) is int else False


def only(app, ident):
    """The one way a book is fetched by, for its status; None for both."""
    found = way(app, ident)
    return found if found in VIA else None


def other(app, ident, via=_ASK):
    """The one way a book keeps to, when the last search for it, less than
    two hours ago, found no row by that way while the other way had some;
    else None (also once the book keeps to another way, or to none). With
    `via` (that way, or None when it was not so) that is written down
    first."""
    if via is not _ASK:
        for name in VIA:
            _recent(app, "none-by-" + name, ident, name == via)
    found = only(app, ident)
    return found if found and _recent(app, "none-by-" + found, ident, None) else None


def _one_way(sentence, via):
    return sentence % {"via": via, "other": [name for name in VIA if name != via][0]}


def wanted_hint(app, ident):
    """The hint of a book that has no file and nothing on its way."""
    if nothing(app, ident):
        return say.NOTHING_HINT
    if other(app, ident):
        return _one_way(say.ONE_WAY_HINT, other(app, ident))
    if by_hand(app, ident):
        return say.BY_HAND
    return say.NOT_SEARCHED if way(app, ident) is True else parts.WANTED


def hinted(app, ident, hint):
    """A hint or a check's sentence as it is, or, when it names books.retry
    for a book that is picked for only once a way is named, with the word
    that the retry needs "via": without it, after a failed download grabbed
    by hand for such a book, the hint would name a retry that is refused."""
    if (isinstance(hint, str) and "books.retry" in hint and "\"via\"" not in hint
            and way(app, ident) is True):
        return hint + say.RETRY_WAY
    return hint


NO_DESCRIPTION = "stalled:getting_info"  # the check of a torrent nobody has described


def says(app, ident, own):
    """The room's sentences for a check (`own`), with the one for "nothing
    is on its way" as the last search and the way the book was wanted by
    make it."""
    own = {name: hinted(app, ident, text) for name, text in own.items()}
    asking = own.get(NO_DESCRIPTION)
    if only(app, ident) == "torrent" and isinstance(asking, str) and asking.endswith(
            say.ANY_ROW):               # no word for the way the user ruled out
        own[NO_DESCRIPTION] = asking[:-len(say.ANY_ROW)] + say.TORRENTS_ALONE
    if nothing(app, ident):
        return dict(own, **{"trouble:wanted": say.NOTHING_CHECK})
    if other(app, ident):              # a retry would find that way empty again
        return dict(own, **{"trouble:wanted": _one_way(
            say.ONE_WAY_CHECK, other(app, ident))})
    if by_hand(app, ident):            # a retry would find the same rows again
        return dict(own, **{"trouble:wanted": say.BY_HAND_CHECK})
    if way(app, ident) is True:
        return dict(own, **{"trouble:wanted": say.NOT_SEARCHED_CHECK})
    return own
