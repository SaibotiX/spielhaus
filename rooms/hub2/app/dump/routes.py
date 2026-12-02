# rooms/hub2/app/dump/routes.py — the dump import's pages and forms, and
# the routing table of the feature (the JSON answers are in
# jsonroutes.py):
#   GET  /hub/import                 the Import page (listpage.py)
#   POST /hub/import                 a new import from the start form (or
#        JSON from the page's script), then its plan page
#   GET  /hub/import/<id>            the plan page (planpage.py)
#   POST /hub/import/<id>/plan       the review form saved
#   POST /hub/import/<id>/base       base folder and keep switch, every
#        row not sorted by a proposal planned again by rule
#   POST /hub/import/<id>/apply      the review form saved (when it is
#        sent along), then applied
#   POST /hub/import/<id>/discard    staging removed, the import discarded
#   POST /hub/import/<id>/remove     a finished import off the list
# A save with refused values stores the others and shows the page again
# with one sentence per refusal; nothing is applied then.

from core import pages, routing, web
from dump import applying, checks, jsonroutes, listpage, piles, plan
from dump import planpage, staging

ID = r"/hub/import/(?P<id>[0-9]{1,12})"
ITEM = ID + r"/items/(?P<item>[0-9]{1,12})"
API = r"/hub/api/dump/(?P<id>[0-9]{1,12})"
REVIEW_FIELDS = 20000

DONE = {"discarded": "The import was discarded.",
        "removed": "The import was removed from the list.",
        "saved": "The plan is saved.",
        "replanned": "Every row's folder was planned again.",
        "busy": "An apply is running already; wait a moment and reload."}


def _first(form, name, default=""):
    return web.form_value(form, name, default)


def _dump_or_404(req):
    found = piles.get(req.app.db, int(req.params["id"]))
    if found is None:
        raise web.HttpError(404, sentence=jsonroutes.GONE)
    return found


def _back(dump_id, **query):
    return web.redirect(pages.url("import", dump_id, query=query or None))


def list_page(req):
    return web.html(listpage.page(req.app, DONE.get(req.arg("done"), "")))


def create(req):
    """A new import: JSON from the page's script, or the plain form."""
    if web.media_type(req.headers.get("Content-Type")) == web.JSON_TYPE:
        return jsonroutes.create_json(req)
    form = req.form()
    try:
        dump_id = jsonroutes.new_dump(req.app, _first(form, "folder"),
                                      _first(form, "keep") == "on")
    except ValueError as error:
        return web.html(listpage.page(req.app, error=str(error)), 400)
    return _back(dump_id)


def plan_page(req):
    dump = _dump_or_404(req)
    message = DONE.get(req.arg("done"), "")
    if req.arg("applied"):
        message = _applied_words(req.arg("applied"), req.arg("failed"))
    return web.html(planpage.page(req.app, dump, message))


def _applied_words(applied, failed):
    try:
        applied, failed = int(applied), int(failed or "0")
    except ValueError:
        return ""
    words = "%d applied" % applied
    if failed:
        words += ", %d not: see the rows marked Not applied." % failed
    else:
        words += "."
    return words


def _live(req):
    try:
        return piles.live(req.app.db, int(req.params["id"]))
    except piles.Gone:
        raise web.HttpError(409, sentence=jsonroutes.GONE) from None


def save(req):
    app = req.app
    dump = _live(req)
    problems = plan.save_review(app, dump, req.form())
    if problems:
        fresh = piles.get(app.db, dump["id"])
        return web.html(planpage.page(app, fresh, "The other values are "
                                      "saved.", problems))
    return _back(dump["id"], done="saved")


def base(req):
    app = req.app
    dump = _live(req)
    form = req.form()
    try:
        names = checks.folder_names(_first(form, "folder"))
    except checks.Invalid as refused:
        return web.html(planpage.page(app, dump, "", [refused.sentence]),
                        400)
    piles.update(app, dump["id"], target_folder=checks.folder_text(names),
                 keep_folders=_first(form, "keep") == "on")
    plan.replan(app, dump["id"])
    return _back(dump["id"], done="replanned")


def apply(req):
    app = req.app
    dump = _live(req)
    form = req.form()
    if form:                         # the review form sent along
        problems = plan.save_review(app, dump, form)
        if problems:
            fresh = piles.get(app.db, dump["id"])
            return web.html(planpage.page(
                app, fresh, "Nothing was applied; the other values are "
                "saved.", problems))
    try:
        counts = applying.apply(app, dump["id"])
    except applying.Busy:
        return _back(dump["id"], done="busy")
    except piles.Gone:
        raise web.HttpError(409, sentence=jsonroutes.GONE) from None
    return _back(dump["id"], applied=counts["applied"],
                 failed=counts["failed"])


def discard(req):
    app = req.app
    dump = _dump_or_404(req)
    if dump["state"] in piles.LIVE:
        staging.remove_dir(app, dump["id"])
        piles.update(app, dump["id"], state="discarded")
    return web.redirect("/hub/import?done=discarded")


def remove(req):
    app = req.app
    dump = _dump_or_404(req)
    if dump["state"] in piles.LIVE:
        raise web.HttpError(409, sentence="Discard the import first.")
    staging.remove_dir(app, dump["id"])
    piles.remove(app, dump["id"])
    return web.redirect("/hub/import?done=removed")


def routes():
    """The feature's rows, in match order."""
    Route = routing.Route
    j = jsonroutes
    upload = dict(fmt="json", cap=web.CAP_DOCUMENT, types=web.UPLOAD_TYPES,
                  stream=True, refusal="Send the file as the raw body.")
    json_in = dict(fmt="json", types=(web.JSON_TYPE,))
    review = dict(fields=REVIEW_FIELDS)
    return [
        Route("GET", r"/hub/import", list_page, "cookie"),
        Route("POST", r"/hub/import", create, "cookie",
              types=(web.FORM_TYPE, web.JSON_TYPE)),
        Route("GET", ID, plan_page, "cookie"),
        Route("GET", ID + r"/plan\.json", j.plan_get, "cookie", fmt="json"),
        Route("POST", ID + "/items", j.add_items, "cookie", **upload),
        Route("POST", ITEM + "/proposal", j.proposal, "cookie", **json_in),
        Route("POST", ID + "/plan", save, "cookie", **review),
        Route("POST", ID + "/base", base, "cookie"),
        Route("POST", ID + "/apply", apply, "cookie", **review),
        Route("POST", ID + "/discard", discard, "cookie"),
        Route("POST", ID + "/remove", remove, "cookie"),
        Route("POST", r"/hub/api/dump", j.create_json, "key", **json_in),
        Route("GET", API, j.plan_get, "key", fmt="json"),
        Route("DELETE", API, j.delete_json, "key", fmt="json"),
        Route("POST", API + "/items", j.add_items, "key", **upload),
        Route("POST", API + r"/items/(?P<item>[0-9]{1,12})/proposal",
              j.proposal, "key", **json_in),
        Route("POST", API + "/apply", j.apply_json, "key", fmt="json",
              types=(web.JSON_TYPE, web.FORM_TYPE)),
    ]
