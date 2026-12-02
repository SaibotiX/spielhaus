# rooms/hub2/app/dump/planpage.py — the plan of one import
# (/hub/import/<id>): what the hub did not take, "Add more files", where
# things go (the base folder and whether the pile's own folders are kept,
# with "Plan the folders again"), the summary line, the review form (every
# row editable, the dates tick-able, one calendar for the whole import)
# with Save and Apply, and what went where for the rows already applied.
# It is a page of plain forms: everything but sending files works without
# a script.

from core import pages
from dump import listpage, piles, plan, rowhtml

_STATE_LEAD = {
    "open": "Check the plan below, change what you like, then press Apply.",
    "planned": "Check the plan below, change what you like, then press "
               "Apply.",
    "applying": "An apply stopped half-way; press Apply to finish it.",
    "done": "Everything is applied. The files sent to the hub were removed "
            "from its staging.",
    "discarded": "This import was discarded; nothing of it was applied.",
}

_REFUSED = """<details class="fold dump-refused"><summary>{count}</summary>
<ul>{items}</ul></details>
"""

_WHERE = """<details class="fold dump-where"><summary>Where things go: \
{place}</summary>
<form method="post" action="{action}">
<label for="dump-base">Base folder</label>
<input id="dump-base" name="folder" type="text" list="dump-paths" \
value="{base}" maxlength="1000" autocomplete="off">
<label class="check"><input type="checkbox" name="keep" value="on"\
{checked}> Keep the pile’s own folders inside it</label>
<p class="hint">Plans every row’s folder again by this rule. Rows a \
proposal sorted keep theirs.</p>
<button type="submit">Plan the folders again</button>
</form></details>
"""

_REVIEW = """<form class="dump-review" method="post" action="{save}">
<h2>The plan</h2>
<p class="counts" id="dump-summary">{summary}</p>
<label for="dump-calendar">Calendar for the entries</label>
<select id="dump-calendar" name="calendar">{calendars}</select>
{rows}
<p class="dump-buttons"><button type="submit">Save the plan</button> \
<button type="submit" class="primary" formaction="{apply}">Apply</button></p>
<p class="hint">Apply puts the files into Files and the entries into the \
calendar. Applying again later adds nothing twice.</p>
</form>
"""

_END = """<form method="post" action="{action}"{confirm}>
<button type="submit"{cls}>{label}</button></form>
"""


def summary_text(counts):
    files = pages.plural(counts["files"], "file", "files")
    into = pages.plural(counts["folders"], "folder", "folders")
    new = pages.plural(counts["new_folders"], "new folder", "new folders")
    entries = pages.plural(counts["entries"], "calendar entry",
                           "calendar entries")
    return "%s into %s (%s), %s." % (files, into, new, entries)


def _calendars(app, dump):
    chosen = plan.calendar_of(app, dump)
    return pages.join(pages.render(
        '<option value="{v}"{s}>{n}</option>', v=row["slug"], n=row["name"],
        s=pages.Safe(" selected") if row["slug"] == chosen
        else pages.Safe("")) for row in plan.calendar_choices(app))


def _refused(dump):
    pairs = dump["counts"].get("refused") or []
    if not pairs:
        return pages.Safe("")
    count = pages.plural(len(pairs), "file was not taken",
                         "files were not taken")
    return pages.render(_REFUSED, count=count, items=pages.join(
        pages.render("<li><strong>{n}</strong>: {s}</li>", n=pair[0],
                     s=pair[1]) for pair in pairs if len(pair) == 2))


def _where(dump):
    place = dump["target_folder"] or "the top of Files"
    if dump["keep_folders"]:
        place += ", with the pile’s own folders"
    return pages.render(_WHERE, place=place, base=dump["target_folder"],
                        action=pages.url("import", dump["id"], "base"),
                        checked=pages.Safe(" checked")
                        if dump["keep_folders"] else pages.Safe(""))


def _results(applied):
    if not applied:
        return pages.Safe("")
    return pages.render('<h2>What went where</h2>\n<ul class="dump-results">'
                        '{rows}</ul>\n',
                        rows=pages.join(rowhtml.done_row(i) for i in applied))


def page(app, dump, message="", problems=()):
    items = piles.items(app.db, dump["id"])
    dates = piles.dates(app.db, dump["id"])
    live = dump["state"] in piles.LIVE
    open_items = [i for i in items if i["state"] != "applied"]
    applied = [i for i in items if i["state"] == "applied"]
    parts = []
    if message:
        parts.append(pages.notice(message))
    parts += [pages.error_line(p) for p in problems]
    parts.append(_refused(dump))
    if live:
        parts.append(pages.render(
            '<details class="fold dump-more" data-dump-dropzone><summary>'
            'Add more files</summary>{box}</details>\n',
            box=listpage.upload_box(dump["id"])))
        parts.append(_where(dump))
    if live and open_items:
        rows = pages.join(rowhtml.open_row(i, dates.get(i["id"], []))
                          for i in open_items)
        parts.append(pages.render(
            _REVIEW, save=pages.url("import", dump["id"], "plan"),
            apply=pages.url("import", dump["id"], "apply"),
            summary=summary_text(plan.summary(app, items, dates)),
            calendars=_calendars(app, dump), rows=rows))
    elif live:
        parts.append(pages.paragraph("No files yet: send some with Add "
                                     "more files."))
    parts.append(_results(applied))
    if live:
        parts.append(pages.render(
            _END, action=pages.url("import", dump["id"], "discard"),
            cls=pages.Safe(' class="danger"'), label="Discard this import",
            confirm=pages.Safe(' data-confirm="Discard this import? The '
                               'files sent to it are removed from the hub; '
                               'what was applied stays."')))
    else:
        parts.append(pages.render(
            _END, action=pages.url("import", dump["id"], "remove"),
            cls=pages.Safe(""), label="Remove from the list",
            confirm=pages.Safe("")))
    parts.append(pages.render('<p><a class="button" href="/hub/import">All '
                              'imports</a></p>\n'))
    parts.append(listpage.datalist(app.db))
    return pages.layout(dump["name"], pages.join(parts), current="dump",
                        lead=_STATE_LEAD.get(dump["state"], ""))
