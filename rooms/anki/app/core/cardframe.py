# rooms/anki/app/core/cardframe.py — the card frame: the one document in
# which a card's own HTML and scripts are shown, and the two files of Anki's
# own that the page hands into it.
#
# A deck can come from anybody, and its cards may hold scripts (many
# decks do: a quiz that is clicked, sounds that are played). A script
# that ran in one of the room's pages could do everything the user can do
# in the room. So cards are shown in a frame whose headers take all of that
# away:
#   - `sandbox allow-scripts` (in the header, so it holds however the
#     document is opened): scripts run, but the document belongs to no site.
#     It has no cookie, and the hallway refuses whatever it asks of any room
#     of the house (a request from no site is a cross-site request).
#   - nothing may be loaded or sent anywhere: no address at all is allowed
#     for scripts, pictures, sounds, fonts or connections, only what the
#     page around the frame handed in (blob:) or what is written out in the
#     card (data:). A card cannot phone home, and cannot fetch from outside.
#   - no pop-up, no form, no frame inside it; DNS lookups ahead of time off.
# The page around it (www/cardframe.js) hands in Anki's own reviewer script
# and style, then each card with its pictures and sounds, and takes back
# only a few plain words (show the answer, a rating, the typed text, a
# link to open), each of which it checks itself.
#
# Whether a card's own scripts run at all is the user's switch, and it is
# off until the user turns it on (Files screen). Off (STRICT): the only
# scripts the frame runs are the room's own start script (named in the
# policy by its hash) and what that one hands in, Anki's reviewer; a card's
# scripts and its click handlers are not run, and a deck is then nothing but
# text, pictures and sound. On (LOOSE): a card's scripts run, shut in as
# described above. What no header can take from a running script is the
# browser's own "connect ahead" to a host name of the script's choosing: a
# slow way to smuggle out a few words of what the frame shows. That is why
# the switch is the user's: on for decks the user trusts.

import base64
import hashlib
import os

from core import pages
from core.web import HttpError, Response, Route, json_response

_SHUT = ("sandbox allow-scripts; default-src 'none'; script-src %s; "
         "style-src 'unsafe-inline' blob: data:; img-src blob: data:; media-src blob: data:; "
         "font-src blob: data:; connect-src 'none'; frame-src 'none'; child-src 'none'; "
         "worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; "
         "webrtc 'block'; frame-ancestors 'self'")
LOOSE = _SHUT % "'unsafe-inline' 'unsafe-eval' blob: data:"
STRICT = _SHUT % "'sha256-%s' blob:"
BOOT = "frame/boot.js"
SETTING = "card_scripts"
# what the page fetches and hands in: name -> (content type, files of the build)
KIT = {"kit.js": ("text/javascript; charset=utf-8", ("js/reviewer.js",)),
       "kit.css": ("text/css; charset=utf-8", ("css/webview.css", "css/reviewer.css"))}


class BadFrame(Exception):
    """The frame's own script cannot be put into its document."""


def _etag(body):
    return '"%s"' % hashlib.sha256(body).hexdigest()[:32]


class CardFrame:
    def __init__(self, files, build, store):
        boot = files.body(BOOT)
        if boot is None:
            raise BadFrame("www/%s is missing" % BOOT)
        text = boot.decode("utf-8")
        if "</script" in text.lower() or "<!--" in text:
            raise BadFrame("www/%s holds text that would end its script tag" % BOOT)
        self._store = store
        self._page = (pages.FRAME % text).encode("utf-8")
        # the start script as the browser hashes it: everything between its tags
        inline = self._page.split(b"<script>", 1)[1].split(b"</script>", 1)[0]
        self._strict = STRICT % base64.b64encode(hashlib.sha256(inline).digest()).decode("ascii")
        self._kit = {}
        if build.installed():
            for name, (kind, parts) in KIT.items():
                try:
                    body = b"\n".join(self._read(build.web, part) for part in parts)
                except OSError:
                    continue
                self._kit[name] = (body, kind, _etag(body))

    @staticmethod
    def _read(web, part):
        with open(os.path.join(web, *part.split("/")), "rb") as handle:
            return handle.read()

    def ready(self):
        """Whether the build's reviewer script and style were found."""
        return len(self._kit) == len(KIT)

    def scripts(self):
        """The user's switch: may a card's own scripts run? Off unless set."""
        row = self._store.one("SELECT value FROM meta WHERE key = ?", (SETTING,))
        return row is not None and row["value"] == "1"

    def set_scripts(self, on):
        with self._store.tx() as tx:
            tx.execute("INSERT INTO meta (key, value) VALUES (?, ?)"
                       " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       (SETTING, "1" if on else "0"))

    def policy(self):
        return LOOSE if self.scripts() else self._strict

    def page(self, req):
        policy = self.policy()
        etag = _etag(self._page + policy.encode("ascii"))
        headers = [("Content-Security-Policy", policy), ("X-Content-Type-Options", "nosniff"),
                   ("Referrer-Policy", "no-referrer"), ("X-DNS-Prefetch-Control", "off"),
                   ("Cache-Control", "no-cache"), ("ETag", etag)]
        if req.headers.get("If-None-Match", "") == etag:
            return Response(304, b"", headers)
        return Response(200, self._page, [("Content-Type", "text/html; charset=utf-8")] + headers)

    def kit(self, req):
        found = self._kit.get(req.params["name"])
        if found is None:
            raise HttpError(404)
        body, kind, etag = found
        headers = [("ETag", etag), ("Cache-Control", "no-cache"),
                   ("X-Content-Type-Options", "nosniff")]
        if req.headers.get("If-None-Match", "") == etag:
            return Response(304, b"", headers)
        return Response(200, body, [("Content-Type", kind)] + headers)

    def switch(self, req):
        on = req.json().get("on")
        if type(on) is not bool:
            raise HttpError(400)
        self.set_scripts(on)
        return json_response({"scripts": on})


def routes(app):
    # The document itself holds nothing but the room's own small script, and
    # a frame that started itself again has no cookie to show: it needs no
    # login. What is handed into it does.
    return [Route("GET", r"/anki/frame", app.cardframe.page, "none"),
            Route("GET", r"/anki/frame/(?P<name>kit\.js|kit\.css)", app.cardframe.kit, "any"),
            Route("PUT", r"/anki/api/frame/scripts", app.cardframe.switch, "any")]
