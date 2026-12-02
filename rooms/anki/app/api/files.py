# rooms/anki/app/api/files.py — the API's rows for what comes in and goes
# out as a file: a deck or collection package sent by the page and imported,
# a deck or the whole collection written out and fetched, Anki's own backups
# (list, make, fetch, put back), the check of the collection; and the rows
# every screen asks: how the room is, and how far a long job is.
#
# A file is named by the room, never by the page: an upload gets a random
# name, and only such names are taken back. Replacing the collection (a
# collection package, a backup put back) needs the second look
# (core/tickets.py). The room keeps what it was sent and what it wrote out
# for a few hours at most (engine/keeper.py sweeps both folders).

import os
import re
import secrets

from api.asks import ask, begin, pick
from api.media import decoded, open_plain, receive
from core import stream
from core.web import CAP_JSON, HttpError, Route, json_response

UPLOAD_RE = re.compile(r"[0-9a-f]{32}\.(apkg|colpkg)")
EXPORT_RE = re.compile(r"[0-9a-f]{32}\.(apkg|colpkg)")
BACKUP_RE = re.compile(r"backup-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}\.[0-9]{2}\.[0-9]{2}\.colpkg")
BACKUP_PATTERN = r"backup-[0-9.-]{19}\.colpkg"
IMPORT_FIELDS = ("with_scheduling", "with_deck_configs", "merge_notetypes", "update_notes",
                 "update_notetypes")
REPLACES = ("This puts the package in the place of everything the room holds now: %d note(s) "
            "and %d card(s) would be gone from here. Anki's own backup of them is made first.")


def routes(app):
    data = app.settings.data_dir
    sender = stream.Sender(2, "The room is sending as many files as it can; try again.",
                           ("no_file", "That file is not there (any more)."),
                           "That part lies behind the file's end.")

    def here():
        """What the room holds now, for a sentence before it is replaced."""
        info = ask(app, "engine.info", quiet=True)
        return info["notes"], info["cards"]

    def download(folder, name, shown):
        def opened():
            found = open_plain(os.path.join(data, folder), name)
            return found and (found[0], found[1], "application/octet-stream")

        answer = sender.answer(opened, "")
        return answer.add("Content-Disposition", 'attachment; filename="%s"' % shown) \
                     .add("Cache-Control", "no-store")

    # --- a package comes in ----------------------------------------------
    def upload(req):
        wanted = decoded(req.headers.get("X-Name", "")) or ""
        ending = os.path.splitext(wanted)[1].lower()
        if ending not in (".apkg", ".colpkg"):
            raise HttpError(400, "not_a_package", "The room imports deck packages (.apkg) and "
                            "collection packages (.colpkg).")
        name = secrets.token_hex(16) + ending
        path = receive(app, req, "uploads", name, app.settings.upload_max)
        with open(path, "rb") as handle:
            if handle.read(4) != b"PK\x03\x04":
                os.remove(path)
                raise HttpError(400, "not_a_package", "That file is no Anki package.")
        return json_response({"upload": name, "size": req.length, "replaces": ending == ".colpkg"})

    def named_upload(body):
        name = body.get("upload")
        if not isinstance(name, str) or not UPLOAD_RE.fullmatch(name) \
                or not os.path.isfile(os.path.join(data, "uploads", name)):
            raise HttpError(404, "no_upload", "That upload is not there (any more); send the "
                            "file again.")
        return name

    def import_look(req):
        name = named_upload(req.json())
        if not name.endswith(".colpkg"):
            return json_response({"replaces": False})
        return json_response({"replaces": True, "sentence": REPLACES % here(),
                              "ticket": app.tickets.issue("replace:" + name)})

    def import_start(req):
        body = req.json()
        name = named_upload(body)
        replace = name.endswith(".colpkg")
        if replace:
            app.tickets.redeem(body.get("ticket"), "replace:" + name)
        args = dict(pick(body, *IMPORT_FIELDS), path=os.path.join(data, "uploads", name),
                    replace=replace)
        return begin(app, "files.import", args, "import")

    # --- a package goes out ----------------------------------------------
    def export_start(req):
        body = req.json()
        whole = body.get("whole") is True
        name = secrets.token_hex(16) + (".colpkg" if whole else ".apkg")
        os.makedirs(os.path.join(data, "exports"), mode=0o700, exist_ok=True)
        args = dict(pick(body, "with_scheduling", "with_media"),
                    out=os.path.join(data, "exports", name))
        if whole:
            return begin(app, "files.export_all", args, "export", export=name)
        args["deck"] = body.get("deck", 0)
        return begin(app, "files.export", args, "export", export=name)

    def export_get(req):
        name = req.params["name"]
        return download("exports", name, "anki-export" + os.path.splitext(name)[1])

    # --- Anki's own backups ------------------------------------------------
    def backups(req):
        found = []
        try:
            with os.scandir(os.path.join(data, "backups")) as entries:
                for entry in entries:
                    if BACKUP_RE.fullmatch(entry.name) and entry.is_file(follow_symlinks=False):
                        info = entry.stat(follow_symlinks=False)
                        found.append({"name": entry.name, "size": info.st_size,
                                      "time": int(info.st_mtime)})
        except OSError:
            pass
        return json_response({"backups": sorted(found, key=lambda one: one["name"], reverse=True)})

    def backup_name(req):
        name = req.params["name"]
        if not BACKUP_RE.fullmatch(name):
            raise HttpError(404)
        return name

    def backup_look(req):
        name = backup_name(req)
        return json_response({"sentence": REPLACES % here(),
                              "ticket": app.tickets.issue("restore:" + name)})

    def backup_restore(req):
        name = backup_name(req)
        app.tickets.redeem(req.json().get("ticket"), "restore:" + name)
        return begin(app, "backups.restore", {"name": name}, "restore")

    # --- how the room is, and how far a job is -----------------------------
    def state(req):
        engine = app.engine
        running = engine.running()
        out = {"engine": engine.state, "version": engine.version or engine.build.version(),
               "frame": app.cardframe.ready(), "scripts": app.cardframe.scripts(),
               "pages": app.hosted.fit,
               "job": running and {"id": running.id, "what": running.what},
               "auto": app.keeper.auto(), "failure": (engine.failure or {}).get("sentence", "")}
        if engine.state == "ready":
            out["sync"] = ask(app, "sync.state", quiet=True, quick=True)
            if running is None and not out["failure"]:
                out["collection"] = pick(ask(app, "engine.info", quiet=True, seconds=15),
                                         "notes", "cards", "decks", "notetypes", "scheduler")
        return json_response(out)

    def job(req):
        view = app.engine.job(req.params["id"])
        if view is None:
            raise HttpError(404, "no_job", "The room does not remember that job.")
        return json_response(view)

    def stop(req):
        for op in ("engine.stop", "sync.abort"):
            ask(app, op, quiet=True, quick=True)
        return json_response({})

    return [
        Route("POST", r"/anki/api/files/upload", upload, "any", cap=app.settings.upload_max,
              raw=True),
        Route("POST", r"/anki/api/files/import/look", import_look, "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/files/import", import_start, "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/files/export", export_start, "any", cap=CAP_JSON),
        Route("GET", r"/anki/api/files/exports/(?P<name>[0-9a-f]{32}\.(?:apkg|colpkg))",
              export_get, "any"),
        Route("GET", r"/anki/api/backups", backups, "any"),
        Route("POST", r"/anki/api/backups",
              lambda req: begin(app, "backups.make", {"force": True}, "backup"), "any"),
        Route("GET", r"/anki/api/backups/(?P<name>%s)" % BACKUP_PATTERN,
              lambda req: download("backups", backup_name(req), backup_name(req)), "any"),
        Route("POST", r"/anki/api/backups/(?P<name>%s)/look" % BACKUP_PATTERN, backup_look, "any"),
        Route("POST", r"/anki/api/backups/(?P<name>%s)/restore" % BACKUP_PATTERN, backup_restore,
              "any", cap=CAP_JSON),
        Route("POST", r"/anki/api/check",
              lambda req: begin(app, "check.database", {}, "check"), "any"),
        Route("GET", r"/anki/api/state", state, "any"),
        Route("GET", r"/anki/api/jobs/(?P<id>[0-9a-f]{16})", job, "any"),
        Route("POST", r"/anki/api/jobs/stop", stop, "any"),
    ]
