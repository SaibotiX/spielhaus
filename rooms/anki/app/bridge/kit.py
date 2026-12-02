# rooms/anki/app/bridge/kit.py — what every part of the engine's side
# shares: the table of calls the room's program may make (OPS), the refusal
# a call answers with, and the Engine, which holds the open collection.
#
# A call is a function `name(engine, args) -> dict`, registered with @op. It
# runs in one of two lanes. "work" calls run one after the other in one
# thread: they are the ones that touch the collection. "fast" calls run at
# once in a thread of their own, also while a long work call (a sync, an
# import) is under way: they ask how far that one is, or tell it to stop,
# and must touch nothing else.

import os
import threading

import anki.lang
from anki._backend import RustBackend
from anki.collection import Collection
from anki.errors import BackendError, Interrupted, SyncError, SyncErrorKind

OPS = {}                         # name -> (function, lane)
ISOLATES = {0x2068: None, 0x2069: None}     # the two direction marks of Anki's translated texts, by number


def op(name, lane="work"):
    """Register a call under `name`."""
    def register(function):
        OPS[name] = (function, lane)
        return function
    return register


class Refused(Exception):
    """A call the engine will not do as asked: a code for the page's script
    and one sentence for a person."""

    def __init__(self, code, sentence):
        super().__init__(code)
        self.code = code
        self.sentence = sentence


def plain(text):
    """A string of Anki's without the invisible marks it puts around numbers."""
    return str(text).translate(ISOLATES)


def describe(error):
    """An error as the page is told it. What Anki itself says is a sentence
    made for a person (it can quote a search or a name, so it is shown and
    never logged); anything else is named by its class alone."""
    if isinstance(error, Refused):
        return {"code": error.code, "sentence": error.sentence}
    if isinstance(error, Interrupted):
        return {"code": "interrupted", "sentence": "That was stopped."}
    if isinstance(error, SyncError):
        code = "sync_auth" if error.kind is SyncErrorKind.AUTH else "sync"
        return {"code": code, "sentence": plain(error)}
    if isinstance(error, BackendError):
        return {"code": type(error).__name__, "sentence": plain(error)}
    return {"code": "engine", "sentence": "The engine failed (%s)." % type(error).__name__}


def whole(args, name, low=0, high=2 ** 53):
    """args[name] as a whole number between low and high."""
    value = args.get(name)
    if type(value) is not int or not low <= value <= high:
        raise Refused("bad_request", "The request was not understood (%s)." % name)
    return value


def text(args, name, most=10000, least=0):
    """args[name] as text of at most `most` characters."""
    value = args.get(name)
    if not isinstance(value, str) or not least <= len(value) <= most:
        raise Refused("bad_request", "The request was not understood (%s)." % name)
    return value


def flag(args, name, default=False):
    value = args.get(name, default)
    if type(value) is not bool:
        raise Refused("bad_request", "The request was not understood (%s)." % name)
    return value


def numbers(args, name, most=10000):
    """args[name] as a list of whole numbers (ids)."""
    value = args.get(name)
    if (not isinstance(value, list) or not 0 < len(value) <= most
            or any(type(item) is not int or not 0 < item < 2 ** 53 for item in value)):
        raise Refused("bad_request", "The request was not understood (%s)." % name)
    return value


class Engine:
    """The collection and where it lives. `col` is None while it is closed
    (it could not be opened, or a whole-collection exchange is running)."""

    def __init__(self, data_dir, endpoint="", lang="en"):
        self.data_dir = data_dir
        self.folder = os.path.join(data_dir, "collection")
        self.path = os.path.join(self.folder, "collection.anki2")
        self.backups = os.path.join(data_dir, "backups")
        self.endpoint = endpoint or None       # None: AnkiWeb
        self.lang = lang
        self.col = None
        self.failure = None                    # why the collection is not open
        self.lock = threading.Lock()           # the sync's few shared values
        # One backend (Anki's core) for the engine's whole life: it is
        # also asked how far a long call is while the collection is closed.
        anki.lang.set_lang(lang)
        self.backend = RustBackend(langs=[lang])

    def open(self):
        """Open (or make) the collection; a failure is kept, not raised."""
        for folder in (self.folder, self.backups):
            os.makedirs(folder, mode=0o700, exist_ok=True)
        try:
            self.col = Collection(self.path, backend=self.backend)
            self.failure = None
        except Exception as error:  # told to the page, see describe
            self.col = None
            self.failure = describe(error)

    def need(self):
        """The open collection, or the refusal that says why there is none."""
        if self.col is None or self.col.db is None:
            failure = self.failure or {"code": "closed",
                                       "sentence": "The collection is not open right now."}
            raise Refused(failure["code"], failure["sentence"])
        return self.col

    def close(self):
        if self.col is not None and self.col.db is not None:
            try:
                self.col.close()
            except Exception:  # the engine is going down anyway
                pass
        self.col = None
