# rooms/butler/app/rooms/torrentsnames.py — what a torrent is called while
# the torrent client has no name for it.
#
# A torrent the client has no description of yet ("getting info") is named
# by its hash there, and a hash never goes out, so its row says "(a hash)"
# and torrents.list with "q" cannot find it by its name. The butler knows
# the title of a torrent it grabbed: indexers.grab hands it over
# (call), and row() shows it in place of "(a hash)", with "named_by" so
# that nobody takes it for the client's word. It is kept in the butler's
# memory only, for the last KEPT grabs, and a restart forgets it: the row
# then says "(a hash)", and the torrent's handle still names it.
#
# Only helpers: no errand lives here and nothing registers this module.

import threading

from rooms import clientparts
from rooms import torrentsparts as parts

KEPT = 500
NO_NAME = "(a hash)"                    # what core/fence.py leaves of a hash
BY = "its grab"
_LOCK = threading.Lock()


def _kept(app):
    """{hash, lower case: the title of the search row it was grabbed from}."""
    return app.client("torrents-names", dict)


def call(app, download_id, title):
    """Remember what the grab of one torrent took: the title of its search
    row, as a name that may go out (no address, key or hash in it)."""
    name = clientparts.named(title, 160) if isinstance(title, str) else None
    if not name or name == NO_NAME or not isinstance(download_id, str):
        return
    kept = _kept(app)
    with _LOCK:
        kept.pop(download_id.lower(), None)
        while len(kept) >= KEPT:
            del kept[next(iter(kept))]
        kept[download_id.lower()] = name


def row(app, item):
    """One torrent as its errands show it (rooms/torrentsparts.py: row_of).
    One the client has no name for goes by the title its grab took, with
    "named_by"; the client's own name wins as soon as it has one."""
    view = parts.row_of(item)
    ident = item.get("hash")
    if view.get("name") in (None, NO_NAME) and isinstance(ident, str):
        name = _kept(app).get(ident.lower())
        if name:
            view = dict(view, name=name, named_by=BY)
    return view
