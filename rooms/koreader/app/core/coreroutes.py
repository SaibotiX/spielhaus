# rooms/koreader/app/core/coreroutes.py — the routes every page needs: the
# health ping, the two static files under www/, the login and the logout.
#
# The static files answer at /koreader/www/<name> with no-cache (the browser
# asks again and gets the new file after a code change). Only .js and .css
# files are served, by a name of plain letters.

import os

from core import auth as authmod
from core import pages
from core.web import HttpError, Response, Route, json_response, page_response, redirect

TYPES = {".js": "application/javascript", ".css": "text/css"}
STATIC = r"/koreader/www/(?P<name>[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?:js|css))"


def static_file(app, req):
    name = req.params["name"]
    kind = TYPES.get(os.path.splitext(name)[1])
    if kind is None:
        raise HttpError(404)
    try:
        with open(os.path.join(app.www_dir, name), "rb") as handle:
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
        raise HttpError(403)
    token = app.auth.login(req.field("password"), req.headers)
    if token is None:
        return page_response(pages.login_page("The password is wrong."))
    return redirect("/koreader/").add("Set-Cookie", authmod.cookie_header(token))


def logout_post(app, req):
    if req.session is not None:
        app.auth.logout(req.session.token)
    req.session = None                      # no re-issue on this answer
    return redirect("/koreader/login").add("Set-Cookie",
                                           authmod.clearing_cookie_header())


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    def ping(req):
        return json_response({"ok": True, "code": app.code})

    return [
        Route("GET", r"/koreader/ping", ping, "none", "json"),
        Route("GET", STATIC, bind(static_file), "none", "static"),
        Route("GET", r"/koreader/login", bind(login_get), "none", "page"),
        Route("POST", r"/koreader/login", bind(login_post), "none", "page"),
        Route("POST", r"/koreader/logout", bind(logout_post), "cookie", "page"),
        Route("GET", r"/koreader", lambda req: redirect("/koreader/"), "none", "page"),
    ]
