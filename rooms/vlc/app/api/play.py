# rooms/vlc/app/api/play.py — playing a film or a song through VLC.
#
#   POST   /vlc/api/sessions        start: {"id", "mode": "copy" (the
#                                   picture as the film holds it) or
#                                   "convert" (VLC makes it H.264), "at":
#                                   the second to begin at, "audio": which
#                                   sound track or null, "drawn": a
#                                   subtitle VLC draws into the picture
#                                   ({"track": n} or {"file": n}; convert
#                                   only) or null, "height": the largest
#                                   height of a converted picture, "takes":
#                                   the kinds of sound the page's browser
#                                   plays as they lie in a film (["opus"]),
#                                   "player": a random number the page's
#                                   player made for itself (32 hex digits):
#                                   its run before this one is ended}.
#                                   Answers {"session", "mode", "start",
#                                   "exact"}; 503 "busy" when VLC has its
#                                   hands full with other players' films
#                                   (the page asks again shortly).
#   GET    /vlc/api/sessions/<session>/<number>
#                                   the number-th answer of that session,
#                                   counted from 1 (the last one may be
#                                   asked for again): the pieces that
#                                   became ready, one after the other in
#                                   the body; the header X-Vlc-Answer says
#                                   what they are: {"parts": [[kind,
#                                   bytes], ...], "state": "more", "ended"
#                                   or "failed", "why", "tracks"}
#                                   (engine/session.py, Answer). It waits
#                                   some seconds when nothing is ready.
#   POST   /vlc/api/sessions/<session>/alive
#                                   the page is still there, though it has
#                                   enough of the film for now (a session
#                                   nobody asks for is ended after a while)
#   DELETE /vlc/api/sessions/<session>   end it
#
# A session's name is a long random number that only the page that started
# it knows; whoever holds it and the login may fetch its pieces.

import json
import re

from core.web import CAP_JSON, HttpError, Response, Route, json_response
from engine import session as sessionmod
from engine import sessions as sessionsmod
from media import plans

SESSION = r"/vlc/api/sessions/(?P<session>[0-9a-f]{32})"
WAIT = 8.0                   # seconds a pull waits for something to hand out
GONE = "This is no longer in the house's library."
NO_VLC = "VLC itself was not handed in to this room yet (rooms/vlc/tools/bundle.sh, then rooms/vlc/tools/handin.sh)."
CLOSED = "This film was taken over by another player, or waited too long. Play it again."
OUT_OF_STEP = "The player lost its place in the film. Play it again."
BUSY_CONVERTING = ("VLC is converting another film just now, and this server converts one at a time. "
                   "This one goes on as soon as that one has enough fetched.")
BUSY = "VLC has its hands full with other films just now. This one goes on in a moment."
PLAYER = re.compile(r"[0-9a-f]{32}")
WHY = {
    "unknown": "VLC cannot tell what this file is.",
    "no_copy": "This film's picture cannot be passed on as it is; VLC has to convert it.",
    "no_subtitle": "The film has no such subtitle.",
    "bad_mode": "A film is played as it is (\"copy\") or converted (\"convert\").",
    "no_drawing": ("VLC cannot draw a subtitle into this film and keep its sound whole for this browser. "
                   "The subtitle is shown as text instead."),
}


def routes(app):
    def start(req):
        wanted = req.json()
        ident = wanted.get("id")
        if not isinstance(ident, str) or app.library.find(ident) is None:
            raise HttpError(404, "no_file", GONE)
        if not app.build.installed():
            raise HttpError(503, "no_vlc", NO_VLC)
        facts = app.facts.of(ident)
        index = app.facts.index(ident) if facts and facts.get("matroska") else None
        try:
            plan = plans.make(facts, index, wanted, app.library.kind(ident))
        except plans.Refused as refused:
            raise HttpError(409, refused.code, WHY.get(refused.code, WHY["unknown"]))
        drawn = None
        if plan.drawn is not None and plan.drawn[0] == "file":
            entry = app.library.find(ident)[1]
            number = plan.drawn[1]
            parts = entry.subtitles[number][1] if number < len(entry.subtitles) else None
            opened = app.library.open_beside(ident, parts)
            if opened is None:
                raise HttpError(409, "no_subtitle", WHY["no_subtitle"])
            drawn = opened[0]
        film = app.library.open(ident)
        if film is None:
            if drawn is not None:
                drawn.close()
            raise HttpError(404, "no_file", GONE)
        own = None
        # the room reads the film itself beside VLC: its own sound where VLC brings none, and the
        # moments of its pictures where they are passed on (engine/session.py)
        if plan.own is not None or (plan.mode == plans.COPY and index is not None and plan.exact):
            again = app.library.open(ident)
            if again is None:
                film[0].close()
                if drawn is not None:
                    drawn.close()
                raise HttpError(404, "no_file", GONE)
            own = (again[0], index)
        player = wanted.get("player")
        player = player if isinstance(player, str) and PLAYER.fullmatch(player) else ""
        try:
            run = app.sessions.begin(plan, film[0], drawn, player, own)
        except sessionsmod.Full as full:
            raise HttpError(503, "busy", BUSY_CONVERTING if full.converting else BUSY)
        return json_response({"session": run.ident, "mode": plan.mode, "start": plan.start,
                              "exact": plan.exact})

    def pull(req):
        run = app.sessions.get(req.params["session"])
        if run is None:
            raise HttpError(410, "closed", CLOSED)
        try:
            answer = run.pull(int(req.params["number"]), WAIT)
        except sessionmod.OutOfStep:
            raise HttpError(409, "out_of_step", OUT_OF_STEP)
        told = {"parts": [[kind, len(data)] for kind, data in answer.parts], "state": answer.state,
                "why": answer.why, "tracks": answer.tracks}
        return Response(200, b"".join(data for _, data in answer.parts), [
            ("Content-Type", "application/octet-stream"),
            ("X-Vlc-Answer", json.dumps(told, ensure_ascii=True, sort_keys=True)),
            ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")])

    def alive(req):
        run = app.sessions.get(req.params["session"])
        if run is None:
            raise HttpError(410, "closed", CLOSED)
        run.alive()
        return json_response({"alive": True})

    def stop(req):
        app.sessions.end(req.params["session"])
        return json_response({"ended": True})

    return [
        Route("POST", r"/vlc/api/sessions", start, "any", cap=CAP_JSON),
        Route("GET", SESSION + r"/(?P<number>[0-9]{1,9})", pull, "any"),
        Route("POST", SESSION + r"/alive", alive, "any"),
        Route("DELETE", SESSION, stop, "any"),
    ]
