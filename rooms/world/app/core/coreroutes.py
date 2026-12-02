# rooms/world/app/core/coreroutes.py — the routes every page needs: the
# health ping (with the code hash), the login, the logout and the game's
# shell page.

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
        return redirect("/world/").add("Set-Cookie", authmod.cookie_header(token))

    def logout_post(req):
        app.auth.logout(req.session.token)
        req.session = None                      # no re-issue on this answer
        return redirect("/world/login").add("Set-Cookie", authmod.clearing_cookie_header())

    def game(req):
        return page_response(pages.game_page())

    return [
        Route("GET", r"/world/ping", ping, "none"),
        Route("GET", r"/world/login", login_get, "none"),
        Route("POST", r"/world/login", login_post, "none"),
        Route("POST", r"/world/logout", logout_post, "cookie"),
        Route("GET", r"/world", lambda req: redirect("/world/"), "none"),
        Route("GET", r"/world/", game, "cookie"),
    ]
