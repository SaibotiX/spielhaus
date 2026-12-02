# rooms/butler/app/rooms/keepers.py — what the files errands say about the
# store that keeps a library folder (rooms/filescare.py). A title a store
# fetched is taken out with that store's own errand, because the store
# loses track of what is deleted or moved behind its back. No errand lives
# here and nothing registers this module.
#
# That warning is true only for a folder the store lists. A film that came
# through the Tube room and was moved into movies/ is unknown to the Movies
# room, and the warning would send its reader to look for a title there
# that the room never had. So the store is asked.
# Each store's own module says how (LISTED: it holds the store's key, this
# module holds none), and the answer names the title and the room's id of
# it, says that the store lists nothing in that folder, or stays general
# when the store cannot be asked right now or has no list by folders. And
# inside a listed title's folder the store is asked for its own files
# (HELD): what it lists no file of is not its own, and the answer says so.

import posixpath

from core import client as clientmod
from core import shape
from core.opkit import Refused

# library folder -> (its store's room as a sentence names it, the errand
# that takes a title out there)
KEEPERS = {"movies": ("Movies", "movies.delete"),
           "tv": ("Series", "series.delete"),
           "music": ("Music", "music.delete"),
           "books": ("Books", "books.delete"),
           "manga": ("Manga", "manga.delete")}
# library folder -> ask(app, name): the store's (id, title) of the folder
# `name` right under it, None when it lists none there. Filled by the
# stores that list their titles by folder (lister()).
LISTED = {}
# library folder -> ask(app, ident): the paths of the files the store lists
# for its title `ident`, as it writes them. Filled by the stores whose
# titles have a folder each (holder()).
HELD = {}
PATIENCE = 20.0                         # seconds for this one look
LIBRARY = "/library/"                   # where every room sees the library

GENERAL = ("The %s room keeps its own list of what is in this folder and "
           "loses track of a title that is %s behind its back. To take a "
           "whole title out, use `butler %s` instead; do this only when "
           "the user asked for exactly this file or folder.")
KNOWN = ("The %s room lists this folder as %s (its id there: %s) and loses "
         "track of what is %s behind its back. To take the title or a part "
         "of it out, use `butler %s` instead; do this only when the user "
         "asked for exactly this file or folder.")
UNLISTED = ("The %s room lists no title in this folder (it did not fetch "
            "what lies here), so this errand is the one for it.")
# A file that came through the inbox and was moved into a series' folder by
# hand is none of the room's: series.delete has no file of that episode to
# delete.
NOT_ITS_OWN = ("The %s room lists this folder as %s (its id there: %s), but "
               "no file at this path: it did not fetch what lies here, and "
               "its own delete has nothing to take. So this errand is the "
               "one for it.")
# What a move into a store's folder says of a file the store did not fetch
# (rooms/filescare.py).
BY_HAND = (" The %s room did not fetch this. When it lies in the folder of a "
           "title that room knows, the room may take it up as its own at its "
           "next look there: it then lists the file, and deleting the title "
           "in that room deletes it. The %s room plays it either way.")
# The Music room does more than that: it watches its folder and adds by
# itself the artist of a song it finds there, even one it did not know.
# The house's wiring makes such an artist come in with nothing wanted
# (rooms/music/wire.sh), and the note says what the room does.
BY_HAND_MUSIC = (
    " The Music room did not fetch this, and it reads its folder by itself: "
    "within minutes it takes a song up as its own when it can match it to a "
    "track. When the song is of an artist it does not list, it adds that "
    "artist to its list by itself, with no album wanted: nothing more of "
    "them is fetched unless somebody wants it (`butler music.list` shows "
    "the artist; `butler music.delete` takes them out again, with this "
    "file). The room then lists the file, and deleting the artist or the "
    "album in that room deletes it. The Listen room plays it either way.")
# what came by indexers.grab lies here too: straight from Usenet, or by
# torrent or Usenet through the inbox and moved here by hand. The sentence
# names both.
MANGA = ("The Manga room keeps its own list of the chapters it "
         "downloaded into this folder (they lie two folders down, under "
         "their source's name) and loses track of one that is %s behind "
         "its back: for those, use `butler %s` instead. A volume that "
         "`butler indexers.grab` brought is none of them, whether it came "
         "from Usenet straight into this folder or by torrent or Usenet "
         "through the inbox and was moved here: no room keeps a list of "
         "it, manga.delete cannot take it, and this errand is the one "
         "that does. Do this only when the user asked for exactly this "
         "file or folder.")


def lister(store, path, title):
    """An ask for LISTED: the row of `store`'s list at `path` whose folder
    in the library has the name asked for, as (id, its `title`)."""
    def ask(app, name):
        for row in clientmod.as_list(store.get(app, path, timeout=PATIENCE)):
            if not isinstance(row, dict):
                continue
            folder = str(row.get("path") or "").rstrip("/")
            if posixpath.basename(folder) == name:
                return row.get("id"), shape.clean(row.get(title), 120)
        return None
    return ask


def holder(store, path, key):
    """An ask for HELD: the paths of the files `store` lists at `path` for
    the title whose id goes out as `key`. Refused when the answer is no
    list of files with their paths: a list that cannot be read whole does
    not say that a file is none of the store's."""
    def ask(app, ident):
        rows = store.get(app, path, {key: ident}, timeout=PATIENCE)
        if not isinstance(rows, list) or not all(
                isinstance(row, dict) and isinstance(row.get("path"), str)
                for row in rows):
            raise clientmod.refusal("bad_answer", store.room)
        return [row["path"] for row in rows]
    return ask


def _beside(here, path):
    """True when the file `here` lies beside the store's file `path` under
    its name (a picture, a data file, subtitles: rooms/arrbeside.py). The
    store's delete takes such a file with its own, so it is no file "its
    own delete has nothing to take"."""
    from rooms import arrbeside         # built on the Files room, which is built on this module
    folder, name = posixpath.split(here)
    stem = posixpath.splitext(posixpath.basename(path))[0]
    return (folder == posixpath.dirname(path) and name.lower().endswith(arrbeside.SIDE)
            and name.startswith(stem) and name[len(stem):len(stem) + 1] in (".", "-"))


def _its_own(app, parts, ident):
    """False when the store lists its title `ident` in the folder of
    `parts` and no file at that very path, below it or beside it under its
    name; True when it lists one there, when the path is the title's
    folder itself, and when the store has no such list, cannot be asked
    right now or answers what cannot be read."""
    held = HELD.get(parts[0])
    if held is None or len(parts) < 3:
        return True
    try:
        paths = held(app, ident)
    except Refused:
        return True
    here = LIBRARY + "/".join(parts)
    return any(path == here or path.startswith(here + "/") or _beside(here, path)
               for path in paths)


def word(app, parts, done):
    """What a "would" row says about the store of the path `parts`, as
    (instead, store): "instead" warns and names the store's errand, "store"
    says that the store lists nothing there. Both None outside a store's
    folder. `done` is the word for what the errand does ("deleted")."""
    keeper = KEEPERS.get(parts[0])
    if keeper is None:
        return None, None
    if parts[0] == "manga":             # two kinds of thing lie in this folder
        return MANGA % (done, keeper[1]), None
    general = GENERAL % (keeper[0], done, keeper[1])
    ask = LISTED.get(parts[0])
    if ask is None or len(parts) < 2:
        return general, None
    try:
        found = ask(app, parts[1])
    except Refused:
        return general, None            # the store cannot be asked right now
    if found is None:
        return None, UNLISTED % keeper[0]
    ident, title = found
    name = "“%s”" % title if title else "a title"
    if not _its_own(app, parts, ident):
        return None, NOT_ITS_OWN % (keeper[0], name, ident)
    return KNOWN % (keeper[0], name, ident, done, keeper[1]), None
