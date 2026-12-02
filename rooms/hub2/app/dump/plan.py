# rooms/hub2/app/dump/plan.py — the plan of a dump: the rule every new
# item is planned by, the user's review form saved, a sorting proposal
# checked and stored, the summary line and the calendar the dates go to.
#
# By rule: the target folder is the dump's base folder plus the item's
# own folders inside the pile (when the dump keeps them; at most eight
# levels, a deeper file lands in the deepest allowed one), the name is the
# file's name without its ending, a calendar file gets the action
# "calendar" and everything else "file" (or "skip" when the files feature
# does not store it). A proposal ({folder, name, dates, reason} for one
# file, posted by a client: a script with the hub's API key on
# POST /hub/api/dump/<id>/items/<item>/proposal, or a signed-in browser
# on the cookie twin under /hub/import/<id>; no page of the hub posts
# one) only ever becomes a folder path, a name and date rows, each
# through dump.checks; what fails a check is dropped with a note.

from cal import entries as calentries
from dump import checks, piles, staging
from files import documents, filetypes, folders

PROPOSAL_KEYS = ("folder", "name", "dates", "reason")


class Refused(Exception):
    """An item or a proposal the hub does not take; `sentence` says why."""

    def __init__(self, sentence, status=400):
        super().__init__(sentence)
        self.sentence = sentence
        self.status = status


def base_names(text):
    """The folder names of a dump's base folder ([] when it is refused,
    so a bad stored value plans into the top rather than failing)."""
    try:
        return checks.folder_names(text or "")
    except checks.Invalid:
        return []


def rule_folder(dump, relpath):
    names = base_names(dump["target_folder"])
    if dump["keep_folders"]:
        names += checks.pile_names(relpath)
    return checks.folder_text(names[:checks.DEPTH_MAX])


def rule_title(name):
    return documents.clean_title(filetypes.default_title(name)) or "File"


def rule_action(storable, cal_kind):
    if cal_kind:
        return "calendar"
    return "file" if storable else "skip"


def actions_for(item):
    """The actions a row may take: file when the files feature stores it,
    calendar when it is a calendar file, skip always."""
    found = []
    if item["storable"]:
        found.append("file")
    if item["cal_kind"]:
        found.append("calendar")
    return found + ["skip"]


def add_staged(app, dump, one):
    """A Staged file becomes an item planned by rule; (id, new). The same
    file sent twice into a dump is one item (the second copy goes)."""
    same = piles.find_same(app.db, dump["id"], one.sha256, one.relpath,
                           one.name)
    if same is not None:
        staging.unlink_quietly(staging.staged_path(app, dump["id"],
                                                   one.staged))
        return same["id"], False
    if piles.count_items(app.db, dump["id"]) >= piles.ITEMS_MAX:
        staging.unlink_quietly(staging.staged_path(app, dump["id"],
                                                   one.staged))
        raise Refused("An import holds at most %d files; start another "
                      "one." % piles.ITEMS_MAX)
    return piles.add_item(app, dump["id"], {
        "relpath": one.relpath, "name": one.name, "size": one.size,
        "kind": one.kind, "storable": one.storable,
        "cal_kind": one.cal_kind, "cal_entries": one.cal_entries,
        "sha256": one.sha256, "staged": one.staged,
        "folder_text": rule_folder(dump, one.relpath),
        "title": rule_title(one.name),
        "action": rule_action(one.storable, one.cal_kind)}), True


def replan(app, dump_id):
    """Every row not applied and not sorted by a proposal gets its folder by
    rule again (after the base folder or the keep switch changed)."""
    dump = piles.get(app.db, dump_id)
    with app.db.write() as tx:
        for item in piles.items(app.db, dump_id):
            if item["state"] != "applied" and item["ai"] is None:
                tx.execute("UPDATE dump_items SET folder_text = ? WHERE "
                           "id = ?", (rule_folder(dump, item["relpath"]),
                                      item["id"]))


# --- the calendar --------------------------------------------------------------

def calendar_choices(app):
    return calentries.calendars(app)


def calendar_of(app, dump):
    """The slug found dates go to: the dump's own choice, else the Import
    setting, else the calendar feature's default, each only when that
    calendar exists."""
    known = {row["slug"] for row in calentries.calendars(app)}
    for slug in (dump.get("calendar") or "",
                 app.settings.value("dump", "calendar")):
        if slug and slug in known:
            return slug
    return calentries.default_calendar(app)


# --- the summary -----------------------------------------------------------------

def summary(app, items, dates):
    """{files, folders, new_folders, entries} of what an apply would do
    (rows already applied left out)."""
    pending = [i for i in items if i["state"] != "applied"]
    files = [i for i in pending if i["action"] == "file"]
    paths = {i["folder_text"] for i in files}
    existing = {text for _id, text in folders.all_paths(app.db)}
    new = set()
    for text in paths:
        names = text.split(checks.SEPARATOR) if text else []
        for depth in range(1, len(names) + 1):
            prefix = checks.SEPARATOR.join(names[:depth])
            if prefix not in existing:
                new.add(prefix)
    count = 0
    for item in pending:
        if item["action"] == "skip":
            continue
        if item["action"] == "calendar":
            count += item["cal_entries"]
        count += sum(1 for d in dates.get(item["id"], []) if d["chosen"])
    return {"files": len(files), "folders": len(paths),
            "new_folders": len(new), "entries": count}


# --- the review form -------------------------------------------------------------

def save_review(app, dump, form):
    """Store the review form's values (fields a<id>, f<id>, t<id> per
    row; dc<id>, dt<id>, dd<id>, ds<id>, de<id> per date; calendar).
    Every value is checked; a refused one keeps the stored value and adds
    a sentence. Returns the list of sentences."""
    problems = []
    items = {i["id"]: i for i in piles.items(app.db, dump["id"])}
    found_dates = piles.dates(app.db, dump["id"])
    changes, date_changes = [], []
    for item_id, item in items.items():
        if item["state"] == "applied":
            continue
        values = {}
        key = str(item_id)
        if ("a" + key) in form:
            action = _first(form, "a" + key)
            if action in actions_for(item):
                values["action"] = action
            else:
                problems.append("%s: choose what happens to it from the "
                                "list." % item["name"])
        if ("f" + key) in form:
            try:
                values["folder_text"] = checks.folder_text(
                    checks.folder_names(_first(form, "f" + key)))
            except checks.Invalid as refused:
                problems.append("%s: %s" % (item["name"], refused.sentence))
        if ("t" + key) in form:
            try:
                values["title"] = checks.title(_first(form, "t" + key),
                                               item["kind"])[0]
            except checks.Invalid as refused:
                problems.append("%s: %s" % (item["name"], refused.sentence))
        if values:
            changes.append((item_id, values))
        for date in found_dates.get(item_id, []):
            dkey = str(date["id"])
            if ("dd" + dkey) not in form:
                continue
            try:
                row = checks.date_row({
                    "title": _first(form, "dt" + dkey),
                    "date": _first(form, "dd" + dkey),
                    "start": _first(form, "ds" + dkey),
                    "end": _first(form, "de" + dkey),
                    "place": date["place"]})
            except checks.Invalid as refused:
                problems.append("%s, %s: %s" % (item["name"], date["title"],
                                                refused.sentence))
                continue
            date_changes.append((date["id"], ("dc" + dkey) in form, row))
    calendar = _first(form, "calendar") if "calendar" in form else None
    if calendar is not None and calendar not in {
            row["slug"] for row in calentries.calendars(app)}:
        problems.append("Choose a calendar from the list.")
        calendar = None
    with app.db.write() as tx:
        for item_id, values in changes:
            piles.set_plan(tx, item_id, **values)
        for date_id, chosen, row in date_changes:
            piles.set_date(tx, date_id, chosen=chosen, title=row["title"],
                           day=row["day"], start=row["start"],
                           end=row["end"])
    if calendar is not None:
        piles.update(app, dump["id"], calendar=calendar)
    piles.mark_planned(app, dump["id"])
    return problems


def _first(form, name):
    values = form.get(name)
    return values[0].strip() if values else ""


# --- a client's proposal ---------------------------------------------------------

def take_proposal(app, dump, item, answer):
    """Check a proposal {folder, name, dates, reason} for one item and
    store what passes; returns the notes on what was dropped. Refused when
    the item is applied already or the answer is not an object."""
    if item["state"] == "applied":
        raise Refused("This file is in Files already.", 409)
    if not isinstance(answer, dict):
        raise Refused("The answer is not a JSON object.")
    notes = []
    folder_text = title = None
    try:
        folder_text = checks.folder_text(checks.folder_names(
            answer.get("folder", "")))
    except checks.Invalid as refused:
        notes.append("Folder not used: " + refused.sentence)
    try:
        title, more = checks.title(answer.get("name", ""), item["kind"])
        notes += more
    except checks.Invalid as refused:
        notes.append("Name not used: " + refused.sentence)
    rows = []
    raw = answer.get("dates", [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        notes.append("The dates were not a list; none were used.")
        raw = []
    if len(raw) > checks.DATES_MAX:
        notes.append("Only the first %d of %d dates were kept."
                     % (checks.DATES_MAX, len(raw)))
        raw = raw[:checks.DATES_MAX]
    for number, given in enumerate(raw, 1):
        try:
            rows.append(checks.date_row(given))
        except checks.Invalid as refused:
            notes.append("Date %d dropped: %s" % (number, refused.sentence))
    try:
        reason = checks.one_line(answer.get("reason", ""), checks.REASON_MAX,
                                 "reason")
    except checks.Invalid:
        reason = ""
    for row in rows:
        row["notes"] = "Found in “%s” by the import." % item["name"][:150]
    with app.db.write() as tx:
        piles.set_plan(tx, item["id"], folder_text=folder_text, title=title)
        piles.replace_dates(tx, item["id"], rows)
        piles.set_ai(tx, item["id"], {"reason": reason, "notes": notes})
    piles.mark_planned(app, dump["id"])
    return notes
