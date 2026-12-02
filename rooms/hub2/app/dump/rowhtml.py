# rooms/hub2/app/dump/rowhtml.py — the rows of the plan page: one card per
# file with its action, target folder (a datalist of the existing paths),
# name (its real ending shown beside it, never editable), a proposal's
# reason and notes, the dates found in it (each with a tick and editable title,
# day and times), and for an applied row what went where with links (the
# folder in Files, the file, the week of each entry). Field names: a<id>,
# f<id>, t<id> per row; dc<id>, dt<id>, dd<id>, ds<id>, de<id> per date;
# the review form posts them (plan.save_review reads the same names).

from core import pages
from dump import plan
from files import filetypes

ACTION_WORDS = {"file": "Into Files", "calendar": "Into the calendar",
                "skip": "Skip"}

_ROW = """<fieldset class="card dump-row" id="item-{id}" data-item="{id}" \
data-action="{action}">
<legend>{name}</legend>
<p class="meta">{meta}</p>
{error}<label for="a{id}">What happens</label>
<select id="a{id}" name="a{id}" data-row-action>{actions}</select>
{place}{ai}<p class="hub-line" data-row-words></p>
{dates}</fieldset>
"""

# Where a file goes; a calendar file the files feature does not store has
# no folder and no name.
_PLACE = """<label for="f{id}">Folder</label>
<input id="f{id}" name="f{id}" type="text" list="dump-paths" value="{folder}" \
maxlength="1000" autocomplete="off" data-row-folder>
<label for="t{id}">Name</label>
<span class="dump-name"><input id="t{id}" name="t{id}" type="text" \
value="{title}" maxlength="200" autocomplete="off" data-row-title>\
<span class="dump-ext">.{ext}</span></span>
"""

_DATE = """<fieldset class="dump-date">
<legend class="dump-date-head">Entry</legend>
<label class="check"><input type="checkbox" name="dc{id}" value="on"\
{checked}> Put it into the calendar</label>
<label for="dt{id}">Title</label>
<input id="dt{id}" name="dt{id}" type="text" value="{title}" maxlength="200">
<div class="dump-when">
<p><label for="dd{id}">Day</label>
<input id="dd{id}" name="dd{id}" type="date" value="{day}" min="2000-01-01" \
max="2100-12-31" required></p>
<p><label for="ds{id}">From</label>
<input id="ds{id}" name="ds{id}" type="time" value="{start}"></p>
<p><label for="de{id}">To</label>
<input id="de{id}" name="de{id}" type="time" value="{end}"></p>
</div>
{place}</fieldset>
"""

_DONE = """<li class="dump-done" id="item-{id}">
<p class="line"><span class="title">{name}</span> {what}</p>
{entries}</li>
"""


def size_text(size):
    """"812 bytes", "34 KB", "1.2 MB"."""
    if size < 1000:
        return "%d bytes" % size
    if size < 1000 * 1000:
        return "%d KB" % round(size / 1000)
    return "%.1f MB" % (size / 1000000)


def type_word(item):
    if item["kind"] == "ics":
        return "Calendar (iCalendar)"
    return filetypes.label(item["kind"])


def _meta(item):
    parts = []
    if item["relpath"]:
        parts.append(item["relpath"].replace("/", " / "))
    parts.append(type_word(item))
    parts.append(size_text(item["size"]))
    if item["cal_kind"]:
        parts.append(pages.plural(item["cal_entries"], "calendar entry",
                                  "calendar entries"))
    return " · ".join(parts)


def _actions(item):
    words = dict(ACTION_WORDS)
    if item["cal_kind"]:
        words["calendar"] = "Into the calendar (%s)" % pages.plural(
            item["cal_entries"], "entry", "entries")
    return pages.join(pages.render(
        '<option value="{v}"{s}>{w}</option>', v=action, w=words[action],
        s=pages.Safe(" selected") if action == item["action"]
        else pages.Safe("")) for action in plan.actions_for(item))


def _ai(item):
    if item["ai"] is None:
        return pages.Safe("")
    parts = []
    reason = item["ai"].get("reason") or ""
    if reason:
        parts.append(pages.render('<p class="hint">Proposal: {r}</p>',
                                  r=reason))
    notes = [str(n) for n in item["ai"].get("notes") or []][:60]
    if notes:
        parts.append(pages.render(
            '<ul class="hint dump-notes">{n}</ul>',
            n=pages.join(pages.render("<li>{t}</li>", t=n) for n in notes)))
    if not parts:
        parts.append(pages.render('<p class="hint">Sorted by a proposal.</p>'))
    return pages.join(parts)


def _date(date):
    place = pages.render('<p class="meta">{p}</p>', p=date["place"]) \
        if date["place"] else pages.Safe("")
    return pages.render(_DATE, id=date["id"], title=date["title"],
                        day=date["day"], start=date["start"],
                        end=date["end"], place=place,
                        checked=pages.Safe(" checked") if date["chosen"]
                        else pages.Safe(""))


def open_row(item, dates):
    """A row that is not applied yet: the editable card."""
    error = pages.error_line("Not applied: " + item["error"]) \
        if item["state"] == "failed" and item["error"] else pages.Safe("")
    place = pages.render(_PLACE, id=item["id"], folder=item["folder_text"],
                         title=item["title"], ext=item["kind"]) \
        if item["storable"] else pages.Safe("")
    return pages.render(_ROW, id=item["id"], name=item["name"],
                        action=item["action"], meta=_meta(item),
                        error=error, actions=_actions(item), place=place,
                        ai=_ai(item),
                        dates=pages.join(_date(d) for d in dates))


def _folder_link(result, text):
    folder = result.get("folder")
    href = pages.url("files", "folder", folder) if folder else "/hub/files"
    return pages.render('<a href="{h}">{t}</a>', h=href,
                        t=text or "the top of Files")


def done_row(item):
    """An applied row: what went where, with links."""
    result = item["result"]
    if result.get("skipped"):
        what = pages.render('<span class="quiet">skipped</span>')
    elif item["action"] == "calendar":
        words = "%s added, %d already there" % (
            pages.plural(result.get("added", 0), "entry", "entries"),
            result.get("existing", 0))
        if result.get("refused"):
            words += ", %d left out" % result["refused"]
        if result.get("first_day"):
            what = pages.render('→ <a href="{h}">{w}</a>', w=words,
                                h=pages.url("week", query={
                                    "d": result["first_day"]}))
        else:
            what = pages.render("→ {w}", w=words)
    else:
        doc = result.get("document")
        name = item["title"] + ("." + item["kind"])
        what = pages.render(
            '→ {folder} as <a href="{h}">{n}</a>{same}',
            folder=_folder_link(result, item["folder_text"]),
            h=pages.url("documents", doc) if doc else "/hub/files", n=name,
            same=pages.Safe(" (it was there already)")
            if result.get("existing") else pages.Safe(""))
    entries = result.get("entries") or []
    listed = pages.Safe("")
    if entries:
        listed = pages.render('<ul class="dump-entries-made">{e}</ul>',
                              e=pages.join(pages.render(
                                  '<li><a href="{h}">{d}</a>: {t}{x}</li>',
                                  h=pages.url("week", query={"d": e["day"]}),
                                  d=pages.day_label(e["day"]), t=e["title"],
                                  x=pages.Safe("") if e.get("created")
                                  else pages.Safe(" (already there)"))
                                  for e in entries[:60]))
    return pages.render(_DONE, id=item["id"], name=item["name"], what=what,
                        entries=listed)
