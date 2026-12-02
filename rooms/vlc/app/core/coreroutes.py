# rooms/vlc/app/core/coreroutes.py — the routes every page needs: the health
# ping (with the code hash), the login, the logout
# and the player's shell page.

from core import auth as authmod
from core import pages
from core.web import HttpError, Route, json_response, page_response, redirect


def routes(app):
    def ping(req):
        return json_response({"ok": True, "code": app.code})

    def login_get(req):
        return page_response(pages.login_page())

    def login_post(req):
        if not authmod.login_origin_ok(req.headers):
            raise HttpError(403)
        token = app.auth.login(req.field("password"), req.headers)
        if token is None:
            return page_response(pages.login_page("The password is wrong."), 401)
        return redirect("/vlc/").add("Set-Cookie", authmod.cookie_header(token))

    def logout_post(req):
        app.auth.logout(req.session.token)
        req.session = None                      # no re-issue on this answer
        return redirect("/vlc/login").add("Set-Cookie", authmod.clearing_cookie_header())

    def player(req):
        return page_response(pages.player_page())

    return [
        Route("GET", r"/vlc/ping", ping, "none"),
        Route("GET", r"/vlc/login", login_get, "none"),
        Route("POST", r"/vlc/login", login_post, "none"),
        Route("POST", r"/vlc/logout", logout_post, "cookie"),
        Route("GET", r"/vlc", lambda req: redirect("/vlc/"), "none"),
        Route("GET", r"/vlc/", player, "cookie"),
    ]
