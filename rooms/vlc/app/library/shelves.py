# rooms/vlc/app/library/shelves.py — the house's films and music as the room
# offers them: four shelves (series, movies, tube, music), each a folder of
# the library that the room mounts read-only.
#
# A shelf is shown as the folders it is made of; the names come from the
# folders and the file names (library/names.py). Beside a film or a song the
# room notes what belongs to it: subtitle files that carry its name, and a
# picture for it (a poster or a cover lying in its folder or the one above).
# A look lists names and nothing else: no file is opened to learn about it
# here (VLC does that, at arm's length: engine/probe.py).
#
# Whatever lies in the library was put there by other rooms and came from
# the internet. No link is followed: not on a look, and not when a file is
# opened (open_plain goes down the path folder by folder and refuses a link
# at every step), so nothing outside a shelf can ever be handed out. A file
# is known by its id; no path ever leaves this module, and no name ever
# reaches the log.

import os
import stat
import threading
import time

from library import names

# what a browser is told a file is when it plays it as it is; a film in any
# other wrapping is played through VLC and never sent as it is
VIDEO = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
         ".mkv": "video/x-matroska", ".mov": "video/quicktime", ".ogv": "video/ogg"}
VIDEO_OTHER = (".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts", ".mts", ".vob", ".divx",
               ".3gp", ".asf", ".rmvb", ".rm", ".ogm", ".f4v", ".mxf")
AUDIO = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
         ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav"}
AUDIO_OTHER = (".wma", ".ape", ".wv", ".mka", ".aiff", ".aif", ".ac3", ".dts", ".mpc", ".tta",
               ".m4b", ".dsf", ".amr", ".mp2")
SUBTITLES = (".srt", ".ass", ".ssa", ".vtt")
PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
# a picture for everything in a folder, by its name without the ending
COVERS = ("poster", "cover", "folder", "front", "album", "thumb")
OWN_PICTURE = ("-poster", "-thumb", "")        # a film's own: "<its name>-poster.jpg"
PLAIN = "application/octet-stream"

# the shelves in the order the page offers them: (id, the word for it, which
# of the room's folders it is, whether a file leads on to the next of its
# folder, as an episode does and a song)
SHELVES = (("series", "Series", True), ("movies", "Movies", False), ("tube", "Tube", False),
           ("music", "Music", True))
MAX_DEPTH = 8                # folders below a shelf that are looked into
MAX_FILES = 50000
MAX_SUBTITLES = 12           # subtitle files noted for one film
LOOK_EVERY = 20.0            # seconds a look at a folder stays good


class Entry:
    """One film or song. parts: its path inside the shelf; kind: "video" or
    "audio"; subtitles: [(label, parts)]; picture: the parts of its picture
    or None."""

    __slots__ = ("id", "parts", "kind", "title", "subtitles", "picture")

    def __init__(self, ident, parts, kind, title):
        self.id = ident
        self.parts = parts
        self.kind = kind
        self.title = title
        self.subtitles = []
        self.picture = None


def open_plain(root, parts):
    """(the file at `parts` inside `root` opened for reading, its size, when
    it was last changed), or None: it is gone, or it or a folder on the way
    to it is no longer what it was (a link, a pipe). The parts are names a
    look found; one that could lead elsewhere (a "..", a name with a slash)
    is refused all the same."""
    if not parts or any(part in ("", ".", "..") or "/" in part or "\0" in part for part in parts):
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            deeper = os.open(part, flags | os.O_DIRECTORY, dir_fd=folder)
            os.close(folder)
            folder = deeper
        # O_NONBLOCK: a pipe put in the file's place must not hold the request
        opened = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=folder)
    except OSError:
        return None
    finally:
        os.close(folder)
    try:
        info = os.fstat(opened)
        if not stat.S_ISREG(info.st_mode):
            raise OSError("no plain file")
        os.set_blocking(opened, True)
        handle = os.fdopen(opened, "rb", buffering=0)
    except OSError:
        os.close(opened)
        return None
    return handle, info.st_size, int(info.st_mtime)


def _label(stem, own):
    """What a subtitle file is called beside its film: what its name has
    more than the film's ("Film.en.srt" beside "Film.mkv" is "en")."""
    rest = stem[len(own):].strip(" .-_")
    return names.shown(rest)[:40] if rest else ""


class Shelf:
    """One shelf. `clock` can be replaced, which keeps a test off the
    clock."""

    def __init__(self, ident, label, root, follows=False, clock=time.monotonic):
        self.id = ident
        self.label = label
        self.follows = follows
        self._root = root
        # a song has the same id here as in the World room, which makes its
        # ids without the shelf's name; a film's id carries it
        self._salt = "" if ident == "music" else ident
        self._clock = clock
        self._looking = threading.Lock()
        self._looked = None
        self._entries = {}           # id -> Entry
        self._tree = {"name": "", "folders": [], "files": []}
        self._cut = False

    def look(self, now=False):
        """Bring the shelf up to date with its folder, unless that was done
        within the last LOOK_EVERY seconds (`now`: look in any case).
        Answers how many files it holds."""
        with self._looking:
            moment = self._clock()
            if not now and self._looked is not None and moment - self._looked < LOOK_EVERY:
                return len(self._entries)
            entries, tree, cut = self._walk()
            self._entries, self._tree, self._cut, self._looked = entries, tree, cut, moment
            return len(entries)

    def _walk(self):
        entries, cut = {}, False
        nodes = {(): {"name": "", "folders": [], "files": [], "cover": ""}}
        covers = {}                  # folder (its parts) -> the parts of its picture
        for current, dirs, files in os.walk(self._root, followlinks=False):
            inside = os.path.relpath(current, self._root)
            above = () if inside == "." else tuple(inside.split(os.sep))
            dirs[:] = sorted((name for name in dirs if not name.startswith(".")), key=names.natural) \
                if len(above) < MAX_DEPTH else []
            media, subtitles, pictures = [], [], {}
            for name in sorted(files, key=names.natural):
                stem, ending = os.path.splitext(name)
                ending = ending.lower()
                if name.startswith("."):
                    continue
                if ending in VIDEO or ending in VIDEO_OTHER:
                    media.append((name, stem, "video"))
                elif ending in AUDIO or ending in AUDIO_OTHER:
                    media.append((name, stem, "audio"))
                elif ending in SUBTITLES:
                    subtitles.append((name, stem))
                elif ending in PICTURES:
                    pictures[stem.lower()] = name
            cover = next((pictures[word] for word in COVERS if word in pictures), None)
            if cover is not None:
                covers[above] = above + (cover,)
            node = nodes.get(above)
            if node is None:
                continue             # its folder was not listed: too deep, or hidden
            for name in dirs:
                child = {"name": names.shown(name), "folders": [], "files": [], "cover": ""}
                nodes[above + (name,)] = child
                node["folders"].append(child)
            front = [names.shown(part) for part in above]
            for name, stem, kind in media:
                if len(entries) >= MAX_FILES:
                    cut = True
                    break
                try:
                    info = os.lstat(os.path.join(current, name))
                except OSError:
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                parts = above + (name,)
                shown = names.shown(stem)
                title = names.without_front(shown, front + [names.unbracketed(part) for part in front])
                entry = Entry(names.file_id(parts, self._salt), parts, kind, title.strip() or shown)
                for sub_name, sub_stem in subtitles:
                    if sub_stem.startswith(stem) and len(entry.subtitles) < MAX_SUBTITLES:
                        entry.subtitles.append((_label(sub_stem, stem), above + (sub_name,)))
                own = next((pictures[(stem + tail).lower()] for tail in OWN_PICTURE
                            if (stem + tail).lower() in pictures), None)
                if own is not None:
                    entry.picture = above + (own,)
                entries[entry.id] = entry
                node["files"].append(entry)
        # a film without a picture of its own takes its folder's, or that of
        # one of the two folders above it (a season takes its series')
        for entry in entries.values():
            folder = entry.parts[:-1]
            for up in range(3):
                if entry.picture is not None or up > len(folder):
                    break
                entry.picture = covers.get(folder[:len(folder) - up])
        return entries, self._plain(nodes[()]), cut

    def _plain(self, node):
        """A folder as the page gets it; empty folders are left out."""
        folders = [self._plain(child) for child in node["folders"]]
        folders = [child for child in folders if child["folders"] or child["files"]]
        files = [{"id": entry.id, "title": entry.title, "kind": entry.kind,
                  "picture": entry.picture is not None} for entry in node["files"]]
        cover = next((entry.id for entry in node["files"] if entry.picture is not None), "") \
            or next((child["cover"] for child in folders if child["cover"]), "")
        return {"name": node["name"], "folders": folders, "files": files, "cover": cover}

    def about(self):
        return {"id": self.id, "label": self.label, "follows": self.follows,
                "files": len(self._entries), "cut": self._cut}

    def catalogue(self):
        """Everything on the shelf, for the page: about() and the folders
        {"name", "cover": the id of a file whose picture stands for the
        folder or "", "folders": [...], "files": [{"id", "title", "kind",
        "picture"}]}."""
        return dict(self.about(), root=self._tree)

    def entry(self, ident):
        return self._entries.get(ident)

    def open(self, parts):
        return open_plain(self._root, parts)


class Library:
    """Every shelf of the house. folders: shelf id -> its folder; a shelf
    without a folder is not offered."""

    def __init__(self, folders, clock=time.monotonic):
        self._shelves = {ident: Shelf(ident, label, folders[ident], follows, clock)
                         for ident, label, follows in SHELVES if folders.get(ident)}

    def shelves(self):
        """Every shelf in one line each (Shelf.about), after a look."""
        for shelf in self._shelves.values():
            shelf.look()
        return [shelf.about() for shelf in self._shelves.values()]

    def shelf(self, ident):
        return self._shelves.get(ident)

    def find(self, ident):
        """(the shelf, the Entry) of the file with this id, or None. A room
        that was just started has not looked yet, and a page may ask for
        the film it showed before: so a file nobody knows is looked for
        once."""
        for look in (False, True):
            for shelf in self._shelves.values():
                if look:
                    shelf.look()
                entry = shelf.entry(ident)
                if entry is not None:
                    return shelf, entry
        return None

    def open(self, ident):
        """(a file opened for reading, its size, when it was last changed,
        what a browser is told it is, its Entry), or None."""
        found = self.find(ident)
        if found is None:
            return None
        shelf, entry = found
        opened = shelf.open(entry.parts)
        if opened is None:
            return None
        return opened + (self.kind(ident) or PLAIN, entry)

    def kind(self, ident):
        """What the file with this id is by its name ("video/mp4", ...): ""
        for a wrapping no browser is told, and for a file nobody knows."""
        found = self.find(ident)
        if found is None:
            return ""
        ending = os.path.splitext(found[1].parts[-1])[1].lower()
        return VIDEO.get(ending) or AUDIO.get(ending) or ""

    def open_beside(self, ident, parts):
        """A file that belongs to the one with this id (a subtitle file, its
        picture), named by the parts a look noted: (handle, size, changed),
        or None."""
        found = self.find(ident)
        if found is None or parts is None:
            return None
        return found[0].open(parts)
