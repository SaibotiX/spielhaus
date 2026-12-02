# rooms/hub2/app/dump/jsonroutes.py — the dump import's JSON answers, for
# the page's scripts (cookie) and their key-auth twins under
# /hub/api/dump/ (scripts with the API key):
#   POST /hub/import  (Content-Type: application/json) and POST /hub/api/dump
#        {name?, folder?, keep?, calendar?} -> 201 {id}
#   POST .../<id>/items?path=<relative folders>&name=<file name>[&unpack=0]
#        the file as the raw body (64 MB at most) -> 201 {ok, items: [{id,
#        name, new}], refused: [{name, sentence}]}; a zip becomes its
#        members (unpack=0 keeps it as one file); a refused file is 415
#        with its sentence and is listed on the plan page
#   GET  /hub/api/dump/<id>  and  GET /hub/import/<id>/plan.json  the plan
#   POST .../<id>/items/<item>/proposal  a script's sorting proposal
#        {folder, name, dates, reason} -> {ok, notes, item}; checked by
#        plan.take_proposal
#   POST /hub/api/dump/<id>/apply -> {applied, failed, done}
#   DELETE /hub/api/dump/<id>  the import discarded and removed
# A dump that is done, discarded or unknown is 404 {error, sentence}.

from core import web
from dump import applying, checks, piles, plan, staging

GONE = "This import is finished, discarded or unknown."


def refusal(status, sentence, error="refused"):
    return web.as_json({"error": error, "sentence": sentence}, status)


def live_dump(req):
    try:
        return piles.live(req.app.db, int(req.params["id"]))
    except piles.Gone:
        raise web.HttpError(404, sentence=GONE) from None


def live_item(req, dump):
    try:
        return piles.item(req.app.db, dump["id"], int(req.params["item"]))
    except piles.Gone:
        raise web.HttpError(404, sentence="This file is not part of the "
                                          "import.") from None


def new_dump(app, folder, keep, name="", calendar=""):
    """Create an import; its id. ValueError with a sentence for a refused
    base folder."""
    try:
        names = checks.folder_names(folder)
    except checks.Invalid as refused:
        raise ValueError(refused.sentence) from None
    return piles.create(app, name=name, target=checks.folder_text(names),
                        keep=keep, calendar=calendar)


def create_json(req):
    """POST /hub/api/dump (and the page's script on /hub/import)."""
    app = req.app
    body = req.json() if req.body else {}
    if not isinstance(body, dict):
        return refusal(400, "Send a JSON object.")
    folder = body.get("folder", app.settings.value("dump", "folder"))
    keep = body.get("keep", app.settings.value("dump", "keep") == "on")
    name = body.get("name", "")
    calendar = body.get("calendar", "")
    if not isinstance(folder, str) or not isinstance(name, str) or \
            not isinstance(calendar, str) or not isinstance(keep, bool):
        return refusal(400, "folder, name and calendar are text, keep is "
                            "true or false.")
    try:
        dump_id = new_dump(app, folder, keep, name, calendar[:40])
    except ValueError as error:
        return refusal(400, str(error))
    return web.as_json({"ok": True, "id": dump_id}, 201)


def add_items(req):
    """One file into the import's staging (a zip becomes its members)."""
    app = req.app
    dump = live_dump(req)
    if (req.length or 0) + piles.total_size(app.db, dump["id"]) > \
            piles.BYTES_MAX:
        return refusal(413, "An import holds at most 4 GB; start another "
                            "one for the rest.")
    relnames = checks.pile_names(req.arg("path"))[:checks.DEPTH_MAX]
    name = checks.file_name(req.arg("name"))
    shown = "/".join(relnames + [name])
    try:
        one = staging.receive(app, dump["id"], req.chunks, name, relnames)
    except staging.Refused as refused:
        piles.add_refused(app, dump["id"], [(shown, refused.sentence)])
        return refusal(415, refused.sentence)
    staged, refused = [one], []
    if one.kind == "zip" and req.arg("unpack", "1") != "0":
        path = staging.staged_path(app, dump["id"], one.staged)
        try:
            staged, refused = staging.unpack(app, dump["id"], path, relnames,
                                             name)
        except staging.Refused as whole:
            piles.add_refused(app, dump["id"], [(shown, whole.sentence)])
            return refusal(415, whole.sentence)
        finally:
            staging.unlink_quietly(path)
    made = []
    for member in staged:
        try:
            item_id, new = plan.add_staged(app, dump, member)
        except plan.Refused as full:
            refused.append(("/".join([member.relpath, member.name]).strip(
                "/"), full.sentence))
            continue
        made.append({"id": item_id, "name": member.name, "new": new})
    piles.add_refused(app, dump["id"], refused)
    if not made and refused:
        return web.as_json({"ok": False, "items": [], "sentence":
                            refused[0][1], "refused": [
                                {"name": n, "sentence": s}
                                for n, s in refused]}, 415)
    return web.as_json({"ok": True, "items": made, "refused": [
        {"name": n, "sentence": s} for n, s in refused]}, 201)


def item_json(item, dates):
    return {"id": item["id"], "name": item["name"],
            "relpath": item["relpath"], "size": item["size"],
            "kind": item["kind"], "storable": bool(item["storable"]),
            "cal_kind": item["cal_kind"],
            "cal_entries": item["cal_entries"], "sha256": item["sha256"],
            "folder": item["folder_text"], "title": item["title"],
            "action": item["action"], "state": item["state"],
            "error": item["error"], "ai": item["ai"],
            "result": item["result"],
            "dates": [{"id": d["id"], "title": d["title"], "day": d["day"],
                       "start": d["start"], "end": d["end"],
                       "place": d["place"], "chosen": bool(d["chosen"]),
                       "uid": d["uid"]} for d in dates]}


def plan_json(app, dump):
    items = piles.items(app.db, dump["id"])
    dates = piles.dates(app.db, dump["id"])
    return {"id": dump["id"], "name": dump["name"], "state": dump["state"],
            "folder": dump["target_folder"],
            "keep": bool(dump["keep_folders"]),
            "calendar": plan.calendar_of(app, dump),
            "refused": dump["counts"].get("refused") or [],
            "summary": plan.summary(app, items, dates),
            "items": [item_json(i, dates.get(i["id"], [])) for i in items]}


def plan_get(req):
    """GET /hub/api/dump/<id> and /hub/import/<id>/plan.json: the plan of
    a live import, or of a finished one (its record)."""
    found = piles.get(req.app.db, int(req.params["id"]))
    if found is None:
        raise web.HttpError(404, sentence=GONE)
    return web.as_json(plan_json(req.app, found))


def proposal(req):
    """A sorting proposal for one file, checked and stored."""
    app = req.app
    dump = live_dump(req)
    item = live_item(req, dump)
    try:
        notes = plan.take_proposal(app, dump, item, req.json())
    except plan.Refused as refused:
        return refusal(refused.status, refused.sentence)
    fresh = piles.item(app.db, dump["id"], item["id"])
    dates = piles.dates(app.db, dump["id"]).get(item["id"], [])
    return web.as_json({"ok": True, "notes": notes,
                        "item": item_json(fresh, dates)})


def apply_json(req):
    app = req.app
    dump = live_dump(req)
    try:
        counts = applying.apply(app, dump["id"])
    except applying.Busy:
        return refusal(409, "An apply is running already; wait a moment.")
    except piles.Gone:
        raise web.HttpError(404, sentence=GONE) from None
    return web.as_json(dict(counts, ok=True))


def delete_json(req):
    """DELETE /hub/api/dump/<id>: discard (staging removed) and remove."""
    app = req.app
    dump_id = int(req.params["id"])
    if piles.get(app.db, dump_id) is None:
        raise web.HttpError(404, sentence=GONE)
    staging.remove_dir(app, dump_id)
    piles.remove(app, dump_id)
    return web.as_json({"ok": True, "deleted": dump_id})

