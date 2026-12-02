# rooms/hub2/app/core/coreroutes.py — core's own routes: the health check,
# the root, the login and logout, the Settings page and the export.
#
# Each handler takes a web.Request and returns a web.Response; by the time
# a handler runs, authentication, the same-origin rule and the body
# limits have been checked (main.py). Every page a login or the root
# leads to is the Week.

from core import auth, pages, routing, settingspage, web

HOME = "/hub/week"         # where the root and a login lead

# --- no login ----------------------------------------------------------------


def ping(req):
    """Never touches the database; 503 with "ok": false when the
    scheduler stalled or a tick job failed five ticks in a row."""
    scheduler = req.app.scheduler
    healthy = scheduler.healthy()
    body = {"ok": healthy, "code": req.app.code,
            "tick_age": scheduler.tick_age()}
    return web.as_json(body, 200 if healthy else 503)


def root(req):
    return web.redirect(HOME)


def login_form(req):
    if req.app.auth.session_from_headers(req.headers) is not None:
        return web.redirect(HOME)
    return web.html(pages.login_page())


def login(req):
    """Right password -> session cookie and 303; wrong -> one second's
    pause (serialised across threads) and 401 with the form again; a form
    sent from another site -> 403."""
    if not auth.login_origin_ok(req.headers):
        raise web.HttpError(403, web.CROSS_ORIGIN)
    given = (req.form().get("password") or [""])[0]
    if not req.app.auth.check_password(given):
        auth.failure_pause(req.app.login_delay)
        return web.html(pages.login_page("That password is not right."), 401)
    # A session the browser still names is ended first (no fixation, no
    # stale rows piling up).
    old = auth.token_from_cookie_header(req.headers.get("Cookie", ""))
    if old is not None:
        req.app.auth.delete_session(old)
    token = req.app.auth.create_session()
    resp = web.redirect(HOME)
    return resp.add("Set-Cookie", auth.cookie_header(token))


# --- cookie --------------------------------------------------------------------


def logout(req):
    req.app.auth.delete_session(req.session.token)
    req.session = None
    resp = web.redirect("/hub/login")
    return resp.add("Set-Cookie", auth.clearing_cookie_header())


def _settings_page(req, values, saved=False, errors=None, status=200):
    page = settingspage.page(req.app.features, values, req.app.tz_name,
                             saved=saved, errors=errors)
    return web.html(page, status)


def settings_form(req):
    return _settings_page(req, req.app.settings.values(),
                          saved=req.arg("saved") == "1")


def settings_save(req):
    """A refused save shows what was typed and a sentence at each wrong
    field; after a save the page says "Saved"."""
    registry = req.app.settings
    form = req.form()
    errors, _changed = registry.apply_form(form)
    if errors:
        typed = dict(registry.values(), **registry.submitted(form))
        return _settings_page(req, typed, errors=errors, status=400)
    return web.redirect("/hub/settings?saved=1")


# --- key, or key or cookie ---------------------------------------------------


def export(req):
    """Every exported table: core's allow-listed rows, then each
    feature's own; never the sessions."""
    app = req.app
    data = app.db.export(app.features, app.settings.stored_keys())
    return web.attachment(web.as_json(data), "hub-export.json")


def table():
    """Core's rows, in match order (the static route is appended last by
    routing.build_routes)."""
    Route = routing.Route
    return [
        Route("GET", r"/hub/ping", ping, "none", fmt="json"),
        Route("GET", r"/hub/?", root, "none"),
        Route("GET", r"/hub/login", login_form, "none"),
        Route("POST", r"/hub/login", login, "none"),
        Route("POST", r"/hub/logout", logout, "cookie"),
        Route("GET", r"/hub/settings", settings_form, "cookie"),
        Route("POST", r"/hub/settings", settings_save, "cookie",
              fields=1000),
        Route("GET", r"/hub/api/export\.json", export, "key-or-cookie",
              fmt="json"),
    ]
