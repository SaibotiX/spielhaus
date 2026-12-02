# rooms/world/app/radio/library.py — the house's music as the radio sees it:
# the audio files of the library's music folder, which the room mounts
# read-only, as artists, albums and songs.
#
# The names come from the folders and the file names, as the Files room
# shows them: the first folder is the artist, the folders below it the
# album, the file the song (an artist, an album and a track number at the
# front of its name are taken off). No file is opened to read its tags, and
# no link is followed (media/files.py says why, and does the listing and the
# opening). The Listen room names music by its tags, so the two can differ.
#
# A song is known by an id made from its path inside the folder. The path
# itself never leaves this module, and no name ever reaches the log.

import os
import re
import threading
import time

from media import files

# what a browser plays, and what it is told the file is
AUDIO = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
         ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav"}
MAX_SONGS = 20000
LOOK_EVERY = 20.0            # seconds a look at the folder stays good

# a track number at the front of a file's name: "03 - ", "03. ", "1-03 - ",
# "03_", "03 "; a bare number before a blank only when it is written with a
# leading zero, so that a title which begins with a number keeps it
_NUMBER = re.compile(r"(?:\d{1,2}-)?(?:\d{1,3}(?:\s*-\s+|\s+-\s*|\.\s+|\)\s+|_+)|0\d{1,2}[\s-]+)")


class Song:
    __slots__ = ("id", "parts", "artist", "album", "title")

    def __init__(self, parts, artist, album, title):
        self.id = files.file_id(parts)
        self.parts = parts
        self.artist = artist
        self.album = album
        self.title = title


def _title(stem, artist, album):
    """A song's title from its file's name: "Artist - Album - 03 - Title"
    and "03. Title" are both "Title"."""
    rest = files.without_front(stem, (artist, album, files.unbracketed(album)))
    numbered = _NUMBER.match(rest)
    if numbered and numbered.end() < len(rest):
        rest = rest[numbered.end():]
    return rest.strip() or stem


class Library:
    """`clock` can be replaced, for example to keep a test off the clock."""

    def __init__(self, root, clock=time.monotonic):
        self._root = root
        self._clock = clock
        self._looking = threading.Lock()
        self._looked = None
        self._songs = {}             # id -> Song
        self._artists = []           # [(artist, [(album, [Song, ...]), ...]), ...]
        self._cut = False

    def look(self, now=False):
        """Bring the list up to date with the folder, unless that was done
        within the last LOOK_EVERY seconds (`now`: look in any case).
        Answers how many songs there are."""
        with self._looking:
            moment = self._clock()
            if not now and self._looked is not None and moment - self._looked < LOOK_EVERY:
                return len(self._songs)
            found, cut, _ = files.walk(self._root, AUDIO, MAX_SONGS)
            songs, tree = {}, {}
            for parts in found:
                artist = files.shown(parts[0]) if len(parts) > 1 else ""
                album = " / ".join(files.shown(part) for part in parts[1:-1])
                stem = files.shown(os.path.splitext(parts[-1])[0])
                song = Song(parts, artist, album, _title(stem, artist, album))
                songs[song.id] = song
                tree.setdefault(artist, {}).setdefault(album, []).append(song)
            artists = []
            # an artist without a name (a file that lies in no folder) comes last
            for artist in sorted(tree, key=lambda name: (name == "", files.natural(name))):
                albums = [(album, sorted(tree[artist][album], key=lambda song: files.natural(song.parts[-1])))
                          for album in sorted(tree[artist], key=files.natural)]
                artists.append((artist, albums))
            self._songs, self._artists, self._cut, self._looked = songs, artists, cut, moment
            return len(songs)

    def catalogue(self):
        """Everything there is, for the page: {"artists": [{"name",
        "albums": [{"name", "songs": [{"id", "title"}]}]}], "songs": how
        many, "cut": whether there were more than the room lists}. A name
        can be empty: a song in no album, a file in no artist's folder."""
        artists = [{"name": artist, "albums": [
            {"name": album, "songs": [{"id": song.id, "title": song.title} for song in songs]}
            for album, songs in albums]} for artist, albums in self._artists]
        return {"artists": artists, "songs": len(self._songs), "cut": self._cut}

    def songs(self):
        """Every song in the catalogue's order."""
        return [song for _, albums in self._artists for _, songs in albums for song in songs]

    def get(self, song_id):
        return self._songs.get(song_id)

    def open(self, song_id):
        """(a song's file opened for reading, its size, what kind of audio
        it is), or None: the library lists no such song, or its file is gone
        or is no plain file any more."""
        song = self._songs.get(song_id)
        if song is None:
            return None
        opened = files.open_plain(self._root, song.parts)
        if opened is None:
            return None
        return opened + (AUDIO[os.path.splitext(song.parts[-1])[1].lower()],)
