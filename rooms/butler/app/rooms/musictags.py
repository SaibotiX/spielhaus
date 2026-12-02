# rooms/butler/app/rooms/musictags.py — the names an album's files carry in
# their own tags, as the Music room reads them from the files themselves.
#
# The Listen room lists an album under those names and never under the
# Music room's title. A box of two discs whose files say "... (Disc 1)" and
# "... (Disc 2)" stands there as two albums, and a search by the Music
# room's title finds neither, though the album is there since the import.
# So listen.find asks here before it calls an album "not shown".
# The Listen room also puts an album's version behind its name, in
# brackets, when the files carry one (the tag the Music room writes its
# "disambiguation" into): "Piano Works (Remastered)" for files that call
# the album "Piano Works". A comparison with the name alone misses such an
# album, so the version is read here too.
#
# The Music room gives the tags of one file per call (GET /trackfile/<id>:
# it reads that file then), so one file of every disc is asked, MOST files
# at most. Nothing here changes anything, and no errand lives here (no
# OPS; the registry does not know this module).

from core import client as clientmod
from core import shape
from core.opkit import Refused

from rooms import musicparts as parts

STORE = parts.STORE
MOST = 6                                # files asked for their tags, one of every disc


def _files(app, ident):
    """The id of one file of every disc of the album, the first of each,
    MOST at most."""
    first = {}
    for row in parts.listed(STORE.get(app, "/track", {"albumId": ident})):
        file_id = row.get("trackFileId")
        if type(file_id) is int and file_id > 0:
            first.setdefault(shape.whole(row.get("mediumNumber"), 0), file_id)
    return [first[disc] for disc in sorted(first)][:MOST]


def names(app, ident):
    """[(album name, artist name, album version)] as the tags of the
    album's files give them, each once; the artist and the version are ""
    when the tags name none. An empty list when the files carry no album
    name, when the album has no file, or when the room could not be asked:
    this is one more look, never a reason for an errand to fail."""
    found = []
    try:
        for file_id in _files(app, ident):
            try:
                tags = clientmod.as_dict(STORE.one(
                    app, "/trackfile/%d" % file_id, "file").get("audioTags"))
            except Refused as refused:
                if refused.error != "unknown":
                    raise
                continue                # this file is gone; the next may be there
            said = (shape.clean(tags.get("albumTitle"), 120) or "",
                    shape.clean(tags.get("artistTitle"), 120) or "",
                    shape.clean(tags.get("disambiguation"), 80) or "")
            if said[0] and said not in found:
                found.append(said)
    except Refused:
        pass                            # what was read until then still holds
    return found
