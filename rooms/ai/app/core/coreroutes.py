# rooms/ai/app/core/coreroutes.py — the routes every page needs: the health
# ping, the static files under www/, the login and the logout.
#
# Static files live in www/<folder>/<file> and answer at the same path under
# /ai/ with no-cache (the browser asks again and gets the new file after a
# code change). Only .js and .css files of the known folders are served.

import os

from core import auth as authmod
from core import pages
from core.web import HttpError, Response, Route, json_response, page_response, redirect

FOLDERS = ("core", "terminal", "workflows", "settings", "xterm")
TYPES = {".js": "application/javascript", ".css": "text/css"}
STATIC = (r"/ai/(?P<folder>" + "|".join(FOLDERS) + r")/"
          r"(?P<name>[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?:js|css))")


def static_file(app, req):
    folder, name = req.params["folder"], req.params["name"]
    kind = TYPES.get(os.path.splitext(name)[1])
    if folder not in FOLDERS or kind is None:
        raise HttpError(404)
    path = os.path.join(app.www_dir, folder, name)
    try:
        with open(path, "rb") as handle:
            body = handle.read()
    except OSError:
        raise HttpError(404)
    return Response(200, body, [("Content-Type", kind),
                                ("X-Content-Type-Options", "nosniff"),
                                ("Cache-Control", "no-cache")])


def login_get(app, req):
    return page_response(pages.login_page())


def login_post(app, req):
    if not authmod.login_origin_ok(req.headers):
        raise HttpError(403, "cross_origin", "This form came from another "
                        "page; open the AI room and try again.")
    token = app.auth.login(req.field("password"), req.headers)
    if token is None:
        return page_response(pages.login_page("The password is wrong."))
    return redirect("/ai/").add("Set-Cookie", authmod.cookie_header(token))


def logout_post(app, req):
    if req.session is not None:
        app.auth.logout(req.session.token)
    req.session = None                      # no re-issue on this answer
    return redirect("/ai/login").add("Set-Cookie",
                                     authmod.clearing_cookie_header())


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    def ping(req):
        return json_response({"ok": True, "code": app.code})

    return [
        Route("GET", r"/ai/ping", ping, "none", "json"),
        Route("GET", STATIC, bind(static_file), "none", "static"),
        Route("GET", r"/ai/login", bind(login_get), "none", "page"),
        Route("POST", r"/ai/login", bind(login_post), "none", "page"),
        Route("POST", r"/ai/logout", bind(logout_post), "cookie", "page"),
        Route("GET", r"/ai", lambda req: redirect("/ai/"), "none", "page"),
    ]
