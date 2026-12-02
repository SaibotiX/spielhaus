# rooms/hub2/app/dump/applying.py — "Apply": the plan of a dump carried
# out, item by item, resumable and idempotent.
#
# Each item is one step: a file goes into its folder (made when missing)
# through files.documents.store with origin "dump" and collision "both"
# (the files feature's own default is that feature's setting and is not
# read here); a calendar file goes through cal.importer.apply; each ticked
# date through cal.entries.create with the uid "dump-" + the first 32 hex
# characters of SHA-256 of (the file's SHA-256 + title + day + start), so
# a second apply adds nothing. The step ends with the row marked applied;
# a failure marks it failed with its sentence and the apply goes on. A row
# already applied is never touched again, and a file whose identical
# content already sits under the same name in its folder (an apply that
# stopped between storing and marking) is taken as stored. When every row
# is applied the staging goes and the dump is done.

import datetime
import hashlib
import os
import threading

from cal import entries as calentries
from cal import importer
from dump import checks, piles, plan, staging
from files import documents, folders

_LOCK = threading.Lock()
ENTRY_MINUTES = 60
GONE = "The staged file is gone; send it again."


class Busy(Exception):
    """Another apply is running."""


class _Failed(Exception):
    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


def date_uid(item_sha256, title, day, start):
    text = item_sha256 + title + day + start
    return "dump-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _chunks(path):
    with open(path, "rb") as handle:
        while True:
            block = handle.read(staging.CHUNK)
            if not block:
                return
            yield block


def apply(app, dump_id):
    """Apply every row not yet applied. Returns {applied, failed, done};
    raises piles.Gone for a dump that is not live and Busy while another
    apply runs."""
    if not _LOCK.acquire(blocking=False):
        raise Busy()
    try:
        dump = piles.live(app.db, dump_id)
        calendar = plan.calendar_of(app, dump)
        piles.update(app, dump_id, state="applying")
        found = piles.dates(app.db, dump_id)
        applied = failed = 0
        for item in piles.items(app.db, dump_id):
            if item["state"] == "applied":
                continue
            try:
                result = _one(app, dump, item, found.get(item["id"], []),
                              calendar)
            except _Failed as failure:
                piles.mark_failed(app, item["id"], failure.sentence)
                failed += 1
                continue
            piles.mark_applied(app, item["id"], result)
            applied += 1
        left = [i for i in piles.items(app.db, dump_id)
                if i["state"] != "applied"]
        if left:
            piles.update(app, dump_id, state="planned")
        else:
            staging.remove_dir(app, dump_id)
            piles.update(app, dump_id, state="done")
        return {"applied": applied, "failed": failed, "done": not left}
    finally:
        _LOCK.release()


def _one(app, dump, item, dates, calendar):
    """One row's step; its result dict, or _Failed."""
    if item["action"] == "skip":
        return {"skipped": True}
    try:
        if item["action"] == "calendar":
            result = _calendar_file(app, dump, item, calendar)
        else:
            result = _file(app, dump, item)
        result["entries"] = _dates(app, item, dates, calendar)
    except (checks.Invalid, folders.Invalid, documents.UploadRefused,
            documents.Collision, calentries.Invalid) as refused:
        raise _Failed(refused.sentence) from None
    except (OSError, ValueError):
        raise _Failed("The file could not be read; send it again.") from None
    return result


def _file(app, dump, item):
    if not item["storable"]:
        raise _Failed("This kind of file is not stored; choose Calendar or "
                      "Skip.")
    path = staging.staged_path(app, dump["id"], item["staged"])
    if not os.path.isfile(path):
        raise _Failed(GONE)
    folder = folders.ensure(app, checks.folder_names(item["folder_text"]))
    same = documents.find(app.db, folder, item["title"], item["kind"])
    if same is not None and same["sha256"] == item["sha256"]:
        return {"document": same["id"], "folder": folder, "existing": True}
    received = documents.receive(app, _chunks(path), item["name"])
    if received.sha256 != item["sha256"]:
        documents.discard(received)
        raise _Failed(GONE)
    stored = documents.store(app, received, folder=folder,
                             title=item["title"], origin="dump",
                             collision="both")
    return {"document": stored.id, "folder": folder}


def _calendar_file(app, dump, item, calendar):
    if not item["cal_kind"]:
        raise _Failed("This is not a calendar file; choose File or Skip.")
    path = staging.staged_path(app, dump["id"], item["staged"])
    if not os.path.isfile(path):
        raise _Failed(GONE)
    data = staging.read_head(path, staging.CAL_MAX + 1)
    if len(data) > staging.CAL_MAX:
        raise _Failed("A calendar file may be at most 8 MB.")
    parsed = importer.parse_ics(data) if item["cal_kind"] == "ics" \
        else importer.parse_csv(data)
    parsed.entries = [dict(entry, source="dump") for entry in parsed.entries]
    counts = importer.apply(app, parsed, calendar)
    days = sorted({_day_of(entry.get("start")) for entry in parsed.entries
                   if _day_of(entry.get("start"))})
    return {"added": counts["added"], "existing": counts["existing"],
            "refused": counts["refused"], "first_day": days[0] if days
            else ""}


def _day_of(value):
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return ""


def _dates(app, item, dates, calendar):
    """Create the ticked dates; [{uid, day, title, created}]."""
    made = []
    for date in dates:
        if not date["chosen"]:
            continue
        uid = date_uid(item["sha256"], date["title"], date["day"],
                       date["start"])
        day = datetime.date.fromisoformat(date["day"])
        if date["start"]:
            start = datetime.datetime.combine(
                day, datetime.time.fromisoformat(date["start"]))
            end = datetime.datetime.combine(
                day, datetime.time.fromisoformat(date["end"])) \
                if date["end"] else \
                start + datetime.timedelta(minutes=ENTRY_MINUTES)
            all_day = False
        else:
            start = end = day
            all_day = True
        _uid, created = calentries.create(
            app, calendar=calendar, title=date["title"], start=start,
            end=end, all_day=all_day, place=date["place"],
            notes=date["notes"], source="dump", uid=uid)
        piles.set_date_uid(app, date["id"], uid)
        made.append({"uid": uid, "day": date["day"], "title": date["title"],
                     "created": created})
    return made
