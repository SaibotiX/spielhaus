#!/usr/bin/env python3
# rooms/world/tools/trial.py — run on a local machine: the World room on this
# machine, for trying the game before anything goes to the server.
#
#   python3 rooms/world/tools/trial.py [--language <folder>] [--dict <folder>]
#           [--ebooks <folder>] [--music <folder>] [--series <folder>]
#           [--movies <folder>] [--tube <folder>] [--ai] [--butler] [--reader]
#           [--cards] [--data <folder>] [--www <folder>] [--port 8094]
#
#   --language  the folder with the tokenizer's dictionary and the two word
#               tables (ipadic.dat, jmdict-pos.dat, word-levels.dat): the
#               data folder of the Yomu plugin
#   --dict      a folder of StarDict dictionary folders (JMdict at least)
#   --ebooks    a folder with EPUB books
#   --music     a folder with music for the radio (artist folders with album
#               folders in them, as the house's library has them)
#   --series, --movies, --tube
#               folders with video files for the screens of the world (a
#               series as folders of seasons, a film in its own folder, as
#               the house's library has them)
#   --ai        let the game ask Claude: a stand-in for the AI room's job
#               door is started, which answers each job with the `claude`
#               program of this machine (tools/headless.py; it must be
#               installed and logged in, and each answer counts against the
#               plan's limits)
#   --butler    let the radio have music "fetched": a stand-in for the
#               butler's door is started, which knows every album it is asked
#               for and, after three looks, puts three tones of its own
#               making into the music folder. The music of --music is copied
#               into the trial's own folder first, so nothing is written
#               into yours. Nothing is downloaded.
#   --reader    let the reading game open a book: a stand-in for the KOReader
#               room is served on the trial's own port (tools/
#               readerstandin.py), which shows the books of --ebooks a few
#               sentences at a time. Without it the keeper of the pages says
#               that the KOReader room does not answer.
#   --cards     let a place have cards done at it: a stand-in for the Anki
#               room is served on the trial's own port (tools/
#               cardsstandin.py), with a small made-up deck and a button
#               that lets a day pass. Without it the place says that the
#               Anki room does not answer.
#   --data      keep the game's state (options, badges, gathered words) in
#               this folder instead of a temporary one
#   --www       serve the page from this folder instead of rooms/world/www:
#               a copy in which something was changed for the trial (where
#               the player wakes up, how fast a crop grows)
#
# Without --language, --dict and --ebooks the world can be walked through,
# and the opponent says what is missing for a duel; without --music the
# radio says that the house has none, and without films the projector says
# the same. It starts the room's own
# program (rooms/world/app, unchanged) on 127.0.0.1 only, with a password
# made for this one run, and prints the address and the password: open it in
# a browser on this machine. The folders named above are only read. Ctrl+C
# ends the trial. Standard library only; never mounted into the container.
# Nothing of the house's own state is touched: this tool has no part in the
# server.

import argparse
import json
import math
import os
import secrets
import shutil
import socketserver
import struct
import sys
import tempfile
import threading
import uuid
import wave
from http.server import BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOM, "app"))
sys.path.insert(0, HERE)

import cardsstandin
import headless
import main
import readerstandin
from core import web

def language_folder(source):
    """The folder with the three language files, read in place."""
    if not os.path.isfile(os.path.join(source, "ipadic.dat")):
        sys.exit("trial: --language: no ipadic.dat in %s" % source)
    return source


class StandInDoor(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The AI room's job API as far as this room uses it (post a job, ask
    after it, cancel it), answered by this machine's own `claude`."""
    daemon_threads = True

    def __init__(self, path):
        self.jobs = {}
        super().__init__(path, StandInHandler)

    def run(self, job_id, job):
        try:
            data = headless.ask(job["prompt"], system=job.get("system", ""), schema=job.get("schema"),
                                model=job.get("model") or "sonnet", effort=job.get("effort") or None)
            self.jobs[job_id] = {"state": "done", "data": data}
        except RuntimeError:
            self.jobs[job_id] = {"state": "failed", "error_code": "claude_error"}


class StandInHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def answer(self, status, value):
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/ai/api/jobs":
            return self.answer(404, {"error": "not_found"})
        job = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        job_id = secrets.token_hex(8)
        self.server.jobs[job_id] = {"state": "running"}
        threading.Thread(target=self.server.run, args=(job_id, job), daemon=True).start()
        return self.answer(202, {"id": job_id, "state": "queued", "position": 0})

    def job(self):
        return self.server.jobs.get(self.path.rpartition("/")[2])

    def do_GET(self):
        found = self.job() if self.path.startswith("/ai/api/jobs/") else None
        if found is None:
            return self.answer(404, {"error": "unknown_job"})
        return self.answer(200, found)

    def do_DELETE(self):
        # the running `claude` is left to finish; its answer is dropped
        if self.job() is None:
            return self.answer(404, {"error": "unknown_job"})
        self.server.jobs[self.path.rpartition("/")[2]] = {"state": "failed", "error_code": "cancelled"}
        return self.answer(200, {"ok": True})


class StandInButler(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The butler's door for the radio as far as this room uses it (look an
    album up, want it, see where it stands). It knows every album asked
    for, and the third look at one finds it arrived: three tones in the
    trial's music folder, under the name it was asked for by."""
    daemon_threads = True

    def __init__(self, path, music):
        self.music = music
        self.asked = {}              # an album's id in the "database" -> the words asked for
        self.wanted = []             # {"words", "looks"}; an album's number is its place + 1
        super().__init__(path, StandInButlerHandler)

    def errand(self, op, args):
        if op == "music.find":
            ident = str(uuid.uuid4())
            self.asked[ident] = str(args.get("q", "")).replace("/", " ").strip()[:80] or "An album"
            return {"found": [{"kind": "album", "album": ident, "title": self.asked[ident],
                               "by": self.asked[ident]}]}
        if op == "music.add" and args.get("album") in self.asked:
            self.wanted.append({"words": self.asked[args["album"]], "looks": 0})
            return {"album": len(self.wanted), "state": "searching"}
        if op == "music.status" and type(args.get("album")) is int and 0 < args["album"] <= len(self.wanted):
            album = self.wanted[args["album"] - 1]
            album["looks"] += 1
            if album["looks"] == 3:
                self.arrive(album["words"])
            return {"album": args["album"], "state": "have" if album["looks"] >= 3 else "downloading"}
        return None

    def arrive(self, words):
        folder = os.path.join(self.music, words, "Fetched by the stand-in")
        os.makedirs(folder, exist_ok=True)
        for number, hertz in enumerate((330, 392, 494), 1):
            with wave.open(os.path.join(folder, "%02d - Tone %d.wav" % (number, number)), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(22050)
                out.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(6.2832 * hertz * n / 22050)))
                                         for n in range(22050 * 8)))


class StandInButlerHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_POST(self):
        call = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
        result = self.server.errand(call.get("op"), call.get("args") or {}) if self.path == "/call" else None
        value = {"ok": True, "result": result} if result is not None else {"ok": False, "error": "unknown_op"}
        body = json.dumps(value).encode("utf-8")
        self.send_response(200 if result is not None else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run():
    parser = argparse.ArgumentParser(description="The World room on this machine, for a trial.")
    parser.add_argument("--language")
    parser.add_argument("--dict")
    parser.add_argument("--ebooks")
    parser.add_argument("--music")
    parser.add_argument("--series")
    parser.add_argument("--movies")
    parser.add_argument("--tube")
    parser.add_argument("--ai", action="store_true")
    parser.add_argument("--butler", action="store_true")
    parser.add_argument("--reader", action="store_true")
    parser.add_argument("--cards", action="store_true")
    parser.add_argument("--data")
    parser.add_argument("--www")
    parser.add_argument("--port", type=int, default=8094)
    args = parser.parse_args()
    for name in ("language", "dict", "ebooks", "music", "series", "movies", "tube", "data", "www"):
        value = getattr(args, name)
        if value and not os.path.isdir(value):
            parser.error("--%s: %s is no folder" % (name, value))

    root = tempfile.mkdtemp(prefix="world-trial-")
    try:
        empty = os.path.join(root, "empty")
        os.mkdir(empty)
        door = ""
        if args.ai:
            door = os.path.join(root, "jobs.sock")
            threading.Thread(target=StandInDoor(door).serve_forever, daemon=True).start()
        music = os.path.abspath(args.music) if args.music else empty
        butler = ""
        if args.butler:
            butler = os.path.join(root, "radio.sock")
            music = shutil.copytree(music, os.path.join(root, "music"))
            threading.Thread(target=StandInButler(butler, music).serve_forever, daemon=True).start()
        password = secrets.token_urlsafe(9)
        settings = main.Settings(
            os.path.abspath(args.data) if args.data else os.path.join(root, "data"),
            password, secrets.token_hex(16),
            language_dir=language_folder(os.path.abspath(args.language)) if args.language else empty,
            dict_dir=os.path.abspath(args.dict) if args.dict else empty,
            ebooks_dir=os.path.abspath(args.ebooks) if args.ebooks else empty,
            music_dir=music, ai_door=door, butler_door=butler,
            film_dirs={kind: os.path.abspath(getattr(args, kind)) if getattr(args, kind) else empty
                       for kind in ("series", "movies", "tube")})
        web.install_hooks()
        os.umask(0o077)
        app = main.App(settings, **({"www_dir": os.path.abspath(args.www)} if args.www else {}))
        if args.reader:
            app.routes.extend(readerstandin.routes(
                readerstandin.Reader(settings.ebooks_dir, settings.reader_books)))
        if args.cards:
            app.routes.extend(cardsstandin.routes(cardsstandin.Cards()))
        server = web.make_server(app, "127.0.0.1", args.port)
        print("trial: open  http://localhost:%d/world/  on this machine" % args.port)
        print("trial: the password for this run:  %s" % password)
        print("trial: Ctrl+C ends it", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("trial: ended", flush=True)


if __name__ == "__main__":
    run()
