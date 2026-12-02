# rooms/vlc/app/media/facts.py — what is known about a film or a song: what
# VLC says it holds (engine/probe.py), kept in the room's database so that
# VLC is asked once for each file and not at every look, and for a Matroska
# film its own index (matroska/index.py), kept in memory.
#
# Two facts VLC does not always tell: the exact kind of a film's picture
# (which a browser must be told before it takes a picture that is passed
# on), and how many pictures a second the film has. VLC's word for the kind
# comes through a pipe with the film's first pictures, and for some H.264
# films it never comes, because VLC writes nothing while a run is held. A
# Matroska film says both in its own head, which the room reads itself; so
# where VLC's word is missing, the film's is taken. Without the kind such a
# film could only be converted.
#
# What is kept carries the number of the form it was kept in (MADE): a row
# of another form is asked about anew.
#
# A file is known again by its id, its size and the moment it was last
# changed: a film that was replaced by a better copy is asked about anew.
# Only a few files are asked about at the same time; VLC answers in less
# than a second, and a page that opens a folder of a hundred films must not
# start a hundred runs.

import json
import threading

from engine import codecs, probe
from matroska import ebml
from matroska import index as indexmod
from matroska.ebml import Bad

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS facts (file TEXT PRIMARY KEY, size INTEGER NOT NULL,"
    " changed INTEGER NOT NULL, told TEXT NOT NULL)",
)
AT_A_TIME = 2
MADE = 2                     # the form of what is kept: with a picture's rate and VLC's number of every track
KEPT_MOST = 20000            # files whose facts are kept
INDEXES_KEPT = 16


class Facts:
    """store: core.store.Store; library: library.shelves.Library; build,
    env: the unpacked VLC and what a run of it is told; `ask` can be
    replaced (a test can ask a stand-in)."""

    def __init__(self, store, library, build, env, ask=probe.ask):
        store.ensure(SCHEMA)
        self._store = store
        self._library = library
        self._build = build
        self._env = env
        self._ask = ask
        self._places = threading.BoundedSemaphore(AT_A_TIME)
        self._lock = threading.Lock()
        self._indexes = {}           # (ident, size, changed) -> Index or None

    def of(self, ident):
        """The facts of the file `ident` (engine/probe.read says what they
        are, plus "matroska": whether the room can read the film's own
        index), or None: there is no such file, VLC is not there, or VLC
        cannot tell."""
        opened = self._library.open(ident)
        if opened is None:
            return None
        handle, size, changed = opened[0], opened[1], opened[2]
        row = self._store.one("SELECT size, changed, told FROM facts WHERE file = ?", (ident,))
        if row is not None and row["size"] == size and row["changed"] == changed:
            handle.close()
            try:
                facts = json.loads(row["told"])
            except ValueError:
                facts = None
            if isinstance(facts, dict) and facts.get("made") == MADE:
                return facts
            opened = self._library.open(ident)
            if opened is None:
                return None
            handle = opened[0]
        if not self._build.installed():
            handle.close()
            return None
        with self._places:
            facts = self._ask(self._build, self._env, handle)       # closes the file
        if facts is None:
            return None
        facts["matroska"] = self.index(ident) is not None
        facts["made"] = MADE
        self._own_word(ident, facts)
        self._keep(ident, size, changed, facts)
        return facts

    def _keep(self, ident, size, changed, facts):
        told = json.dumps(facts, ensure_ascii=True, sort_keys=True)
        with self._store.tx() as tx:
            tx.execute("INSERT INTO facts (file, size, changed, told) VALUES (?, ?, ?, ?)"
                       " ON CONFLICT (file) DO UPDATE SET size = excluded.size,"
                       " changed = excluded.changed, told = excluded.told", (ident, size, changed, told))

    def _own_word(self, ident, facts):
        """Where VLC did not say the exact kind of the picture or its rate
        and the film is Matroska, take them from the film's own head. Only
        a kind the room can pass on has such a name."""
        picture = facts.get("picture")
        if not isinstance(picture, dict):
            return
        index = self.index(ident)
        track = next((one for one in index.tracks if one.kind == "video" and not one.locked), None) \
            if index is not None else None
        if track is None:
            return
        if not picture.get("rate") and track.piece_ns:
            picture["rate"] = probe.rate_of(1e9 / track.piece_ns)
        if picture.get("name"):
            return
        try:
            kind = codecs.kind_of(track.codec, track.private)
        except codecs.Unsupported:
            return
        if kind.video:
            picture["name"] = kind.name

    def index(self, ident):
        """The Matroska index of the film `ident`, or None: it is no
        Matroska film, or its index cannot be read."""
        opened = self._library.open(ident)
        if opened is None:
            return None
        handle, size, changed = opened[0], opened[1], opened[2]
        key = (ident, size, changed)
        try:
            with self._lock:
                if key in self._indexes:
                    return self._indexes[key]
            found = None
            file = ebml.File(handle, size)
            if indexmod.is_matroska(file):
                try:
                    found = indexmod.read(file)
                except (Bad, OSError):
                    found = None
            with self._lock:
                while len(self._indexes) >= INDEXES_KEPT:
                    self._indexes.pop(next(iter(self._indexes)))
                self._indexes[key] = found
            return found
        finally:
            handle.close()

    def sweep(self):
        """Forget the facts of files beyond KEPT_MOST (the oldest rows)."""
        with self._store.tx() as tx:
            tx.execute("DELETE FROM facts WHERE rowid IN (SELECT rowid FROM facts"
                       " ORDER BY rowid DESC LIMIT -1 OFFSET ?)", (KEPT_MOST,))
