# rooms/swarm/app/api/control.py — the operator's buttons.
#
#   POST /swarm/api/control {"do": ...}
#     start     end the baseline now and let the crawl begin
#     hold      hold the crawl (the index stays and keeps being checked)
#     run       let it run again
#     release   close the breaker after it latched
#     rotate    end this generation now: archive it and begin an empty one.
#               It cannot be taken back, so it wants a second look: the
#               call must name the generation it ends ("generation": 3),
#               and a call that names another one is refused.
#   POST /swarm/api/archives/<n>/merge   put archived generation n back
#               into the living index (keeper/merge.py). Refused while
#               another merge runs, and when the index and that
#               generation's database together would not fit under the cap.
# Every button is an event in the room's list (keeper/events.py).

import os
import threading

from core.web import CAP_JSON, HttpError, Route, json_response
from db import pg
from keeper import archive
from keeper import merge as mergemod

BUTTONS = ("start", "hold", "run", "release", "rotate")


def routes(app):
    def control(req):
        body = req.json()
        word = body.get("do")
        if word not in BUTTONS:
            raise HttpError(400, "bad_button", "No such button.")
        if word == "rotate" and body.get("generation") != app.state.generation:
            raise HttpError(409, "second_look", "Name the generation that is to end (it is generation %d)."
                            % app.state.generation)
        return json_response({"changed": app.keeper.operator(word)})

    def merge(req):
        number = int(req.params["generation"])
        meta = next((item for item in archive.listing(app.settings.archive_dir)
                     if item["generation"] == number), None)
        if meta is None:
            raise HttpError(404)
        latest = app.recorder.latest or {}
        size = latest.get("db_bytes")
        if not app.keeper.schema_ok or size is None or app.state.rotation is not None:
            raise HttpError(409, "no_index", "The index is not ready for a merge right now.")
        if size + latest.get("wal_bytes", 0) + int(meta.get("db_bytes") or 0) > app.settings.cap_bytes:
            raise HttpError(409, "no_room", "The index and that generation together would not fit under the cap.")
        with app.merge_lock:
            if app.merge_state.get("running"):
                raise HttpError(409, "busy", "A merge is running.")
            app.merge_state.clear()
            app.merge_state.update({"running": True, "generation": number})

        def work():
            counts = {}
            try:
                with app.pool.conn() as conn:
                    conn.set_timeout(3600)
                    try:
                        counts = mergemod.merge(conn, archive.paths(app.settings.archive_dir, number)[0])
                    finally:
                        conn.set_timeout(60)
                app.events.add("merge_done", app.now(), generation=number, read=counts["read"],
                               new=counts["new"], files=counts["files"])
            except (pg.PgError, pg.PgGone, OSError, EOFError) as error:
                counts = {"error": type(error).__name__}
            finally:
                with app.merge_lock:
                    app.merge_state.clear()
                    app.merge_state.update(dict(counts, running=False, generation=number))

        if not os.path.isfile(archive.paths(app.settings.archive_dir, number)[0]):
            with app.merge_lock:
                app.merge_state.clear()
            raise HttpError(404)
        threading.Thread(target=work, name="swarm-merge", daemon=True).start()
        return json_response({"started": True})

    return [
        Route("POST", r"/swarm/api/control", control, "any", CAP_JSON),
        Route("POST", r"/swarm/api/archives/(?P<generation>[0-9]{1,6})/merge", merge, "any", CAP_JSON),
    ]
