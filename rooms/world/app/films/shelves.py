# rooms/world/app/films/shelves.py — the house's films as a screen sees
# them: one shelf for each kind (series, movies, tube), each a folder of the
# library that the room mounts read-only.
#
# The names come from the folders and the file names: the first folder is
# the group (a series, a film's folder, a channel), the folders below it
# the part (a season), the file the film. No file is opened to learn about
# it, and no link is followed (media/files.py says why, and does the listing
# and the opening). Only files a browser can play are listed; other video
# files are counted, so that the page can say how many stay in the Watch
# room. A film is known by an id made from its kind and its path; no path
# ever leaves this module, and no name ever reaches the log.

import os
import threading
import time

from media import files

# what a browser may play, and what it is told the file is
VIDEO = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
         ".mkv": "video/x-matroska", ".mov": "video/quicktime", ".ogv": "video/ogg"}
# video in a wrapping no browser plays: counted, never listed
OTHER = frozenset((".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts", ".vob", ".divx",
                   ".3gp", ".asf", ".rmvb"))
# the kinds a screen can show, in the order the page offers them: (its name,
# the word for it, whether a film leads on to the next one of its part, as
# an episode does to the next of its season)
KINDS = (("series", "Series", True), ("movies", "Movies", False), ("tube", "Tube", False))
MAX_FILMS = 20000
LOOK_EVERY = 20.0            # seconds a look at a folder stays good


class Film:
    __slots__ = ("id", "parts", "group", "part", "title")

    def __init__(self, kind, parts, group, part, title):
        self.id = files.file_id(parts, salt=kind)
        self.parts = parts
        self.group = group
        self.part = part
        self.title = title


class Shelf:
    """The films of one kind. `clock` can be replaced, for example to keep
    a check off the clock."""

    def __init__(self, kind, label, root, follows=False, clock=time.monotonic):
        self.kind = kind
        self.label = label
        self.follows = follows
        self._root = root
        self._clock = clock
        self._looking = threading.Lock()
        self._looked = None
        self._films = {}             # id -> Film
        self._groups = []            # [(group, [(part, [Film, ...]), ...]), ...]
        self._cut = False
        self._hidden = 0

    def look(self, now=False):
        """Bring the list up to date with the folder, unless that was done
        within the last LOOK_EVERY seconds (`now`: look in any case).
        Answers how many films there are."""
        with self._looking:
            moment = self._clock()
            if not now and self._looked is not None and moment - self._looked < LOOK_EVERY:
                return len(self._films)
            found, cut, hidden = files.walk(self._root, VIDEO, MAX_FILMS, noted=OTHER)
            films, tree = {}, {}
            for parts in found:
                group = files.shown(parts[0]) if len(parts) > 1 else ""
                part = " / ".join(files.shown(name) for name in parts[1:-1])
                stem = files.shown(os.path.splitext(parts[-1])[0])
                title = files.without_front(stem, (group, files.unbracketed(group))).strip() or stem
                film = Film(self.kind, parts, group, part, title)
                films[film.id] = film
                tree.setdefault(group, {}).setdefault(part, []).append(film)
            groups = []
            # films that lie in no folder come last, as a group without a name
            for group in sorted(tree, key=lambda name: (name == "", files.natural(name))):
                parts = [(part, sorted(tree[group][part], key=lambda film: files.natural(film.parts[-1])))
                         for part in sorted(tree[group], key=files.natural)]
                groups.append((group, parts))
            self._films, self._groups, self._cut = films, groups, cut
            self._hidden, self._looked = hidden, moment
            return len(films)

    def about(self):
        """The shelf in one line: {"id", "label", "follows": whether a film
        leads on to the next of its part, "films": how many, "cut": whether
        there were more than the room lists, "hidden": how many video files
        no browser can play}."""
        return {"id": self.kind, "label": self.label, "follows": self.follows,
                "films": len(self._films), "cut": self._cut, "hidden": self._hidden}

    def catalogue(self):
        """Everything on the shelf, for the page: about() and {"groups":
        [{"name", "parts": [{"name", "films": [{"id", "title"}]}]}]}. A name
        can be empty: a film in no part, a file in no folder."""
        groups = [{"name": group, "parts": [
            {"name": part, "films": [{"id": film.id, "title": film.title} for film in films]}
            for part, films in parts]} for group, parts in self._groups]
        return dict(self.about(), groups=groups)

    def knows(self, film_id):
        return film_id in self._films

    def open(self, film_id):
        """(a film's file opened for reading, its size, what kind of video
        it is), or None: the shelf lists no such film, or its file is gone
        or is no plain file any more."""
        film = self._films.get(film_id)
        if film is None:
            return None
        opened = files.open_plain(self._root, film.parts)
        if opened is None:
            return None
        return opened + (VIDEO[os.path.splitext(film.parts[-1])[1].lower()],)


class Films:
    """Every shelf of the house. folders: kind -> the folder its films lie
    in; a kind without a folder is not offered."""

    def __init__(self, folders, clock=time.monotonic):
        self._shelves = {kind: Shelf(kind, label, folders[kind], follows, clock)
                         for kind, label, follows in KINDS if folders.get(kind)}

    def kinds(self):
        """Every shelf in one line each (Shelf.about), after a look."""
        for shelf in self._shelves.values():
            shelf.look()
        return [shelf.about() for shelf in self._shelves.values()]

    def shelf(self, kind):
        return self._shelves.get(kind)

    def open(self, film_id):
        """Shelf.open for whichever shelf lists the film. A room that was
        just started has not looked yet, and a page may ask for the film it
        showed before: so a film nobody knows is looked for once."""
        for look in (False, True):
            for shelf in self._shelves.values():
                if look:
                    shelf.look()
                if shelf.knows(film_id):
                    return shelf.open(film_id)
        return None
