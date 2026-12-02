# rooms/anki/app/core/coreroutes.py — the routes every screen needs: the
# health ping (with the code hash), the login and the logout, the shell page
# of each screen, and the engine's last lines.
#
# The screens (SHELLS) are lent: a page of the same door may show one in a
# frame (core/web.py, page_policy). The login and the engine's lines are
# not: whoever types the password, or reads a line that quotes a card, does
# so in a page that stands alone.

from core import auth as authmod
from core import pages
from core.web import HttpError, Route, json_response, page_response, page_policy, redirect

# address pattern -> (the screen the script draws, what `arg` is made from)
SHELLS = (
    (r"/anki/", "decks", None),
    (r"/anki/study/(?P<arg>[0-9]{1,16})", "study", None),
    (r"/anki/add", "note", None),
    (r"/anki/note/(?P<arg>[0-9]{1,16})", "note", None),
    (r"/anki/browse", "browse", None),
    (r"/anki/sync", "sync", None),
    (r"/anki/files", "files", None),
    (r"/anki/stats", "hosted", "graphs"),
    (r"/anki/options/(?P<arg>[0-9]{1,16})", "hosted", "deck-options/%s"),
    (r"/anki/info/(?P<arg>[0-9]{1,16})", "hosted", "card-info/%s"),
)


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
        return redirect("/anki/").add("Set-Cookie", authmod.cookie_header(token))

    def logout_post(req):
        app.auth.logout(req.session.token)
        req.session = None                      # no re-issue on this answer
        return redirect("/anki/login").add("Set-Cookie", authmod.clearing_cookie_header())

    def shell(view, fixed):
        def answer(req):
            given = req.params.get("arg", "")
            arg = fixed % given if fixed and "%s" in fixed else (fixed or given)
            return page_response(pages.app_page(view, arg),
                                 policy=page_policy(req.headers, lent=True))
        return answer

    def log(req):
        return page_response(pages.log_page(app.engine.lines()))

    table = [
        Route("GET", r"/anki/ping", ping, "none"),
        Route("GET", r"/anki/login", login_get, "none"),
        Route("POST", r"/anki/login", login_post, "none"),
        Route("POST", r"/anki/logout", logout_post, "cookie"),
        Route("GET", r"/anki", lambda req: redirect("/anki/"), "none"),
        Route("GET", r"/anki/log", log, "cookie"),
    ]
    table += [Route("GET", pattern, shell(view, fixed), "cookie") for pattern, view, fixed in SHELLS]
    return table
