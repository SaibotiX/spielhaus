# rooms/anki/app/bridge/main.py — the engine's start. This file runs INSIDE
# Anki's own Python (the one the official build ships, unpacked read-only),
# started by the room's program (app/engine/process.py) as
#   <build>/python/bin/python3 -I -S -B /app/bridge/main.py <socket number>
# It opens the collection with Anki's own library and then does what the
# room's program asks, one message at a time (frames.py, kit.py).
#
# The environment is the one the room's program made for it, and holds no
# secret of the room: ANKI_ENGINE_PACKAGES (the build's package folder),
# ANKI_ENGINE_DATA (the room's state folder), ANKI_ENGINE_ENDPOINT (empty:
# sync with AnkiWeb; an address: the sync server the room was given, as
# tools/trial.py --sync-server gives one), ANKI_ENGINE_LANG, HOME, TMPDIR
# and TZ.
#
# It writes nothing to its standard output. What Anki's library prints there
# goes nowhere; what goes wrong is told to the room's program in a message,
# and a crash leaves its last lines on standard error, which the room's
# program keeps in memory and shows on a page behind the login, never in the
# container's log (a line can quote a card).

import os
import queue
import socket
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.environ["ANKI_ENGINE_PACKAGES"])
sys.stdout = open(os.devnull, "w")

import frames
import kit
import ops_browse  # each registers its calls
import ops_decks
import ops_files
import ops_hosted
import ops_lend
import ops_notes
import ops_study
import ops_sync
from anki import buildinfo
from anki.utils import plat_desc


@kit.op("engine.info")
def info(engine, args):
    """What the room's program says about the engine: counts only."""
    col = engine.need()
    return {"version": buildinfo.version, "build": buildinfo.buildhash,
            "notes": col.note_count(), "cards": col.card_count(),
            "decks": len(col.decks.all_names_and_ids()),
            "notetypes": len(col.models.all_names_and_ids()),
            "scheduler": 3 if col.v3_scheduler() else col.sched_ver()}


def serve(sock, engine):
    lock = threading.Lock()
    work = queue.Queue()

    def answer(ident, function, args):
        try:
            message = {"id": ident, "ok": True, "result": function(engine, args)}
        except Exception as error:  # every failure is an answer
            message = {"id": ident, "ok": False, "error": kit.describe(error)}
        try:
            frames.send(sock, lock, message)
        except (frames.Closed, ValueError):
            pass

    def worker():
        while True:
            item = work.get()
            if item is None:
                return
            answer(*item)

    thread = threading.Thread(target=worker, name="work")
    thread.start()
    frames.send(sock, lock, {"hello": True, "version": buildinfo.version,
                             "ready": engine.col is not None, "error": engine.failure})
    closing = None
    while closing is None:
        try:
            message = frames.receive(sock)
        except frames.Closed:
            break
        ident, name, args = message.get("id"), message.get("op"), message.get("args")
        if name == "engine.close":
            closing = ident
            break
        found = kit.OPS.get(name)
        if found is None or not isinstance(args, dict):
            answer(ident, _unknown, {})
        elif found[1] == "fast":
            threading.Thread(target=answer, args=(ident, found[0], args), daemon=True).start()
        else:
            work.put((ident, found[0], args))
    # The room's program said close, or went away: the call in hand is
    # finished, then the collection is closed as Anki closes it.
    work.put(None)
    thread.join()
    engine.close()
    if closing is not None:
        try:
            frames.send(sock, lock, {"id": closing, "ok": True, "result": {}})
        except frames.Closed:
            pass


def _unknown(engine, args):
    raise kit.Refused("unknown_op", "The engine does not know that call.")


def main():
    sock = socket.socket(fileno=int(sys.argv[1]))
    # the sync tells the server what kind of machine asks, as Anki itself does
    os.environ["PLATFORM"] = plat_desc()
    engine = kit.Engine(os.environ["ANKI_ENGINE_DATA"],
                        endpoint=os.environ.get("ANKI_ENGINE_ENDPOINT", ""),
                        lang=os.environ.get("ANKI_ENGINE_LANG", "en") or "en")
    engine.open()
    ops_sync.load(engine)
    serve(sock, engine)
    sock.close()


if __name__ == "__main__":
    main()
