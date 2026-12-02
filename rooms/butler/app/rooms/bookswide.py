# rooms/butler/app/rooms/bookswide.py — the butler's second search for a
# book (rooms/booksroom.py: search; the rule for what may be taken from it
# is in rooms/bookspick.py).
#
# The books room (Bindery) asks the indexers with the book's whole title
# and the author's name in front. Two kinds of book are missed by that:
#   - a title with a subtitle. For "A Title; or, The Other Name" nearly
#     every release is named "A Title" alone, so the room's own search
#     offers next to nothing while the indexers hold plenty. Such a book is
#     asked for a second time with its main title and the author's surname;
#   - a book an indexer lists under its title without the author's name,
#     or answers nothing for when both are asked together, while a search
#     by the title alone lists rows. So when nothing at all was found, the
#     title alone is asked for.
# The room has a free search for this (GET /indexer/search with the words
# in "q"): it answers a bare list of rows shaped like the rows of its book
# search, without the room's "approved" and "rejection" (nothing was
# judged), and it remembers them, so the room's own grab takes one of them
# like any other row.
#
# It only looks: nothing is grabbed here, and a row's download address
# stays inside the butler behind a handle like every other row's. When the
# room does not answer it, or answers something else than a list, the
# second search adds nothing, and rows() says that it was not answered,
# never "the butler asked with the title alone".

from core import client as clientmod
from core.opkit import Refused

from rooms import bookspick as pick

TIMEOUT = 120.0
MOST = 60                               # rows of the second search that are kept


def _asked(app, store, words, have):
    """What the room's free search finds for `words` beyond the rows in
    `have`, each marked "wide": True; [] for no words, None when the room
    does not answer."""
    if not words:
        return []
    try:
        value = store.get(app, "/indexer/search", {"q": words}, timeout=TIMEOUT)
    except Refused:
        return None
    if isinstance(value, dict):         # another build may wrap the list
        value = value.get("results")
    known = {row.get("guid") for row in have}
    found = []
    for row in clientmod.as_list(value):
        guid = row.get("guid")
        if (not isinstance(guid, str) or not guid or guid in known
                or str(row.get("mediaType") or "").lower() == "audiobook"
                or str(row.get("protocol") or "").lower() not in ("usenet", "torrent")):
            continue
        known.add(guid)
        found.append(dict(row, wide=True))
        if len(found) >= MOST:
            break
    return found


def rows(app, store, book, have):
    """What the second search finds beyond the rows the book's own search
    gave (`have`): under the book's short title and its author's surname
    when the title carries a subtitle, and under the title alone when
    nothing at all was found by then; and True when one of the two was
    not answered."""
    found = _asked(app, store, pick.short(book), have)
    missed = found is None
    if not have and not found:
        found = _asked(app, store, pick.bare(book), have)
        missed = missed or found is None
    return found or [], missed
