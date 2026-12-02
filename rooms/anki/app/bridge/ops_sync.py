# rooms/anki/app/bridge/ops_sync.py — the exchange with AnkiWeb, done by
# Anki's own sync code as the desktop program drives it:
# sign in, the usual sync (both sides' changes are merged), the exchange of
# the whole collection when the two sides cannot be merged, and the media.
#
# The AnkiWeb password is used once, to sign in, and is kept nowhere. What
# AnkiWeb answers with (the key every later sync shows, and the address it
# wants to be reached at) is kept in data/anki/sync.json, mode 600, and
# never leaves the engine: no call answers with it. The e-mail address is
# not kept at all.
#
# The whole-collection exchange replaces one side with the other, so it is
# never chosen here: `sync.run` only reports that it is needed and which
# directions AnkiWeb allows, and `sync.full` does the one it is told. Before
# this side is replaced, Anki's own backup is made (ops_files.backup_first).

import json
import os
import tempfile
import time

import kit
import ops_files
from anki.errors import SyncError, SyncErrorKind
from anki.sync_pb2 import SyncAuth, SyncCollectionResponse, SyncLoginRequest

IO_TIMEOUT = 60                  # seconds without a byte before a transfer gives up
KEPT = ("hkey", "endpoint", "last", "result")
FULL = SyncCollectionResponse.ChangesRequired


def _file(engine):
    return os.path.join(engine.data_dir, "sync.json")


def load(engine):
    """Read what was kept; called once at the engine's start."""
    engine.sync = {"hkey": "", "endpoint": "", "last": 0, "result": ""}
    engine.pending = None                    # what the last sync said about a full exchange
    try:
        with open(_file(engine), encoding="utf-8") as handle:
            kept = json.load(handle)
        for name in KEPT:
            if isinstance(kept.get(name), type(engine.sync[name])):
                engine.sync[name] = kept[name]
    except (OSError, ValueError, AttributeError):
        pass


def _keep(engine, **changes):
    with engine.lock:
        engine.sync.update(changes)
        handle, temporary = tempfile.mkstemp(dir=engine.data_dir, prefix=".sync.")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({name: engine.sync[name] for name in KEPT}, out)
        os.chmod(temporary, 0o600)
        os.replace(temporary, _file(engine))


def _auth(engine):
    if not engine.sync["hkey"]:
        raise kit.Refused("signed_out", "Sign in to AnkiWeb first.")
    return SyncAuth(hkey=engine.sync["hkey"],
                    endpoint=engine.sync["endpoint"] or engine.endpoint,
                    io_timeout_secs=IO_TIMEOUT)


def _failed(engine, error):
    """Remember how a sync ended; a refused key signs this side out."""
    if isinstance(error, SyncError) and error.kind is SyncErrorKind.AUTH:
        _keep(engine, hkey="", endpoint="", result="signed_out")
    else:
        _keep(engine, result="failed")


def _media(engine):
    try:
        status = engine.backend.media_sync_status()
    except Exception as error:  # the media sync's own failure, told as it is
        return {"active": False, "error": kit.describe(error)["sentence"]}
    return {"active": status.active, "checked": kit.plain(status.progress.checked),
            "added": kit.plain(status.progress.added),
            "removed": kit.plain(status.progress.removed), "error": ""}


@kit.op("sync.state", lane="fast")
def state(engine, args):
    """Where the sync stands. No key, no address, no name."""
    return {"signed_in": bool(engine.sync["hkey"]), "last": engine.sync["last"],
            "result": engine.sync["result"], "own_server": bool(engine.endpoint),
            "full": engine.pending is not None and
            {"upload": engine.pending["upload"], "download": engine.pending["download"]},
            "media": _media(engine)}


@kit.op("sync.login")
def login(engine, args):
    user = kit.text(args, "user", 200, 1)
    password = kit.text(args, "password", 1000, 1)
    auth = engine.backend.sync_login(SyncLoginRequest(username=user, password=password,
                                                      endpoint=engine.endpoint))
    engine.pending = None
    _keep(engine, hkey=auth.hkey, endpoint="", last=0, result="")
    return {"signed_in": True}


@kit.op("sync.logout")
def logout(engine, args):
    try:
        engine.backend.abort_media_sync()
    except Exception:  # none was running
        pass
    engine.pending = None
    _keep(engine, hkey="", endpoint="", last=0, result="")
    return {"signed_in": False}


@kit.op("sync.run")
def run(engine, args):
    """The usual sync. Answers that it is done, or that the two sides can
    only be exchanged whole and which way AnkiWeb allows."""
    col = engine.need()
    auth = _auth(engine)
    try:
        out = col.sync_collection(auth, True)
    except Exception as error:
        _failed(engine, error)
        raise
    finally:
        col._load_scheduler()                # a sync can change which scheduler is used
    if out.new_endpoint:
        _keep(engine, endpoint=out.new_endpoint)
    said = kit.plain(out.server_message)[:2000]
    if out.required == FULL.NO_CHANGES:
        engine.pending = None
        _keep(engine, last=int(time.time()), result="ok")
        return {"done": True, "said": said}
    engine.pending = {"usn": out.server_media_usn,
                      "upload": out.required != FULL.FULL_DOWNLOAD,
                      "download": out.required != FULL.FULL_UPLOAD}
    _keep(engine, result="full")
    return {"done": False, "said": said, "upload": engine.pending["upload"],
            "download": engine.pending["download"],
            "here": {"notes": col.note_count(), "cards": col.card_count()}}


@kit.op("sync.full")
def full(engine, args):
    """Exchange the whole collection: `upload` true puts this side's in
    AnkiWeb's place, false puts AnkiWeb's in this side's place."""
    upload = kit.flag(args, "upload")
    pending = engine.pending
    if pending is None:
        raise kit.Refused("no_full_sync", "Sync first: only a sync says whether everything "
                          "has to be exchanged.")
    if not pending["upload" if upload else "download"]:
        raise kit.Refused("not_that_way", "AnkiWeb does not allow that direction now.")
    auth = _auth(engine)
    col = engine.need()
    if not upload:
        ops_files.backup_first(engine)
    col.close_for_full_sync()
    try:
        col.full_upload_or_download(auth=auth, server_usn=pending["usn"], upload=upload)
    except Exception as error:
        _failed(engine, error)
        raise
    finally:
        col.reopen(after_full_sync=True)
    engine.pending = None
    _keep(engine, last=int(time.time()), result="ok")
    return {"done": True, "notes": col.note_count(), "cards": col.card_count()}


@kit.op("sync.media")
def media(engine, args):
    """Start the media's exchange when none is running (a sync starts one by
    itself; this is for trying again after it stopped)."""
    engine.need().sync_media(_auth(engine))
    return {}


@kit.op("sync.abort", lane="fast")
def abort(engine, args):
    for stop in (engine.backend.abort_sync, engine.backend.abort_media_sync):
        try:
            stop()
        except Exception:  # nothing of that kind was running
            pass
    return {}


@kit.op("engine.progress", lane="fast")
def progress(engine, args):
    """How far the long call in hand is, as Anki's core reports it."""
    latest = engine.backend.latest_progress()
    kind = latest.WhichOneof("value")
    if kind == "normal_sync":
        part = latest.normal_sync
        return {"kind": "sync", "text": " ".join(filter(None, (
            kit.plain(part.stage), kit.plain(part.added), kit.plain(part.removed))))}
    if kind == "full_sync":
        return {"kind": "bytes", "done": latest.full_sync.transferred,
                "total": latest.full_sync.total}
    if kind == "database_check":
        part = latest.database_check
        return {"kind": "steps", "text": kit.plain(part.stage), "done": part.stage_current,
                "total": part.stage_total}
    if kind in ("importing", "exporting", "media_check"):
        return {"kind": "text", "text": kit.plain(getattr(latest, kind))}
    return {"kind": "none"}


@kit.op("engine.stop", lane="fast")
def stop(engine, args):
    """Ask the long call in hand to stop (an import, a check)."""
    engine.backend.set_wants_abort()
    return {}
