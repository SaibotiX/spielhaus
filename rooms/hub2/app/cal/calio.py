# rooms/hub2/app/cal/calio.py — files in and out of the calendar, and the
# search:
#   GET  /hub/week/import                     the import page: a file field
#        (CSV or iCalendar, told apart by the content), the calendar the
#        entries go to, and the description of the CSV format
#   POST /hub/week/import                     (multipart/form-data) the
#        file: the page again with the result: how many were added, how
#        many were already there, and every refused line with its reason
#   GET  /hub/week/export.ics                 every calendar
#   GET  /hub/week/calendars/<slug>/export.ics  one calendar
#   GET  /hub/week/search?q=                  entries whose title, place
#        or notes hold the words, the soonest first, each with its next
#        date and a link to it
# The upload is read with the standard library's e-mail parser (one part
# named "file", one named "calendar"); nothing of it is stored but the
# entries it holds.

import email.parser
import email.policy

from core import pages, timeutil, web

from cal import calendars, export, importer, occur, prefs, rules, weekdata

MULTIPART = "multipart/form-data"
CAP_IMPORT = 8 * 1000 * 1000
REFUSED_SHOWN = 200
_FORMAT = """<details class="fold cal-format"><summary>The CSV format\
</summary>
<p>The first line names the columns, in any order; <code>title</code> and \
<code>date</code> are needed, the others may be left out:</p>
<pre>title,date,start,end,end_date,calendar,place,notes,repeat
Team meeting,2030-05-20,09:00,10:00,,Work,Room 2,,weekly
Conference,2030-06-10,,,2030-06-12,Work,,,
Review,2030-05-22,15:00,16:00,,,,,weekly/2 on WE until 2031-03-31</pre>
<ul><li>Dates as 2030-05-20, times as 09:00.</li>
<li>No start and no end: a whole-day entry (to <code>end_date</code>, its \
last day).</li>
<li><code>calendar</code>: a calendar's name; empty or unknown: the one \
chosen above.</li>
<li><code>repeat</code>: daily, weekly, monthly or yearly, then /N for \
every N, " on MO,WE" for weekdays, and " until 2031-01-31" or " x10" \
for ten times.</li>
<li>Importing the same file again adds nothing.</li></ul>
</details>
"""
_FORM = """<form class="cal-import" method="post" action="/hub/week/import" \
enctype="multipart/form-data">
<label for="imp-file">CSV or iCalendar file</label>
<input id="imp-file" name="file" type="file" accept=".csv,.ics,text/csv,\
text/calendar" required>
<label for="imp-calendar">Into the calendar</label>
<select id="imp-calendar" name="calendar">{options}</select>
<button type="submit" class="primary">Import</button>
</form>
"""


def multipart_parts(req):
    """{name: (filename or None, bytes)} of a multipart form; 400 when the
    body is not one."""
    ctype = req.headers.get("Content-Type") or ""
    head = ("Content-Type: " + ctype + "\r\nMIME-Version: 1.0\r\n\r\n")
    try:
        message = email.parser.BytesParser(policy=email.policy.HTTP) \
            .parsebytes(head.encode("latin-1") + (req.body or b""))
    except (UnicodeEncodeError, ValueError):
        raise web.HttpError(400) from None
    if not message.is_multipart():
        raise web.HttpError(400)
    parts = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name or name in parts:
            continue
        payload = part.get_payload(decode=True) or b""
        parts[str(name)] = (part.get_filename(), payload)
    return parts


def _options(app, chosen):
    return pages.join(pages.render('<option value="{v}"{s}>{n}</option>',
                                   v=row["slug"], n=row["name"],
                                   s=pages.Safe(" selected")
                                   if row["slug"] == chosen
                                   else pages.Safe(""))
                      for row in calendars.listing(app.db))


def _result(counts, refused):
    parts = [pages.notice("%s added, %s already there, %s refused." % (
        pages.plural(counts["added"], "entry", "entries"),
        counts["existing"], counts["refused"]))]
    if refused:
        shown = sorted(refused, key=lambda pair: pair[0])[:REFUSED_SHOWN]
        parts.append(pages.render(
            '<h2>Refused</h2><ul class="cal-refused">{r}</ul>',
            r=pages.join(pages.render('<li>{s}</li>', s=sentence)
                         for _line, sentence in shown)))
    return pages.join(parts)


def import_page_html(app, chosen=None, result=None, error=None):
    parts = []
    if error:
        parts.append(pages.error_line(error))
    if result is not None:
        parts.append(result)
    parts.append(pages.render(_FORM, options=_options(
        app, chosen or prefs.default_calendar(app))))
    parts.append(pages.render(_FORMAT))
    parts.append(pages.render('<p class="entry-back"><a class="button" '
                              'href="/hub/week">Back to the week</a></p>'))
    return pages.layout("Import entries", pages.join(parts), current="cal")


def import_page(req):
    return web.html(import_page_html(req.app))


def run_import(app, data, filename, slug):
    """(counts, refused) of one file into the calendar `slug`; raises
    ValueError with a sentence for a file that is no calendar file."""
    kind = importer.sniff(data, filename)
    if kind is None:
        raise ValueError("This is neither a CSV file with a known header "
                         "nor an iCalendar file.")
    result = importer.parse_ics(data, app.tz) if kind == "ics" \
        else importer.parse_csv(data)
    counts = importer.apply(app, result, slug)
    print("hub2: calendar import (%s): %d added, %d there, %d refused"
          % (kind, counts["added"], counts["existing"], counts["refused"]),
          flush=True)
    return counts, result.refused


def import_post(req):
    app = req.app
    parts = multipart_parts(req)
    slug = (parts.get("calendar") or (None, b""))[1].decode(
        "utf-8", "replace").strip()
    if calendars.get(app.db, slug) is None:
        slug = prefs.default_calendar(app)
    filename, data = parts.get("file") or (None, b"")
    if not data:
        return web.html(import_page_html(app, slug, error="Choose a file "
                                         "first."), 400)
    try:
        counts, refused = run_import(app, data, filename or "", slug)
    except ValueError as error:
        return web.html(import_page_html(app, slug, error=str(error)), 400)
    return web.html(import_page_html(app, slug, _result(counts, refused)))


# --- export ---------------------------------------------------------------------

def _ics(text, filename):
    resp = web.text(text, "text/calendar; charset=utf-8")
    return web.attachment(resp, filename)


def export_all(req):
    return _ics(export.calendar_text(req.app, None, "Hub"), "hub.ics")


def export_one(req):
    row = calendars.get(req.app.db, req.params["slug"])
    if row is None:
        raise web.HttpError(404)
    return _ics(export.calendar_text(req.app, row["slug"], row["name"]),
                row["slug"] + ".ics")


# --- search ----------------------------------------------------------------------

def _hit(event, occ, names, today):
    if occ is None:
        when, href = "no date left", weekdata.entry_href(event["uid"])
    else:
        when = pages.day_label(occur.day_of(occ["start"]))
        if not occ["all_day"]:
            when += ", " + occ["start"].strftime("%H:%M")
        if occur.day_of(occ["start"]) < today:
            when += " (past)"
        href = weekdata.entry_href(event["uid"], occ["day"]
                                   if occ["repeating"] else None)
    title = occ["title"] if occ else event["title"]
    repeat = rules.describe(event["rule_value"], event["until_value"])
    return pages.render(
        '<li class="cal-hit {cls}"><span class="dot" aria-hidden="true">'
        '</span> <a class="title" href="{h}">{t}</a> <span class="meta">{w}'
        '{r}{p} · {c}</span></li>', cls=names.get(event["calendar"], (
            "cal-none", ""))[0], h=pages.with_back(href, "/hub/week"),
        t=title, w=when, r=" · " + repeat if repeat else "",
        p=" · " + event["place"] if event["place"] else "",
        c=names.get(event["calendar"], ("", event["calendar"]))[1])


def search(req):
    app = req.app
    query = req.arg("q").strip()[:200]
    today = timeutil.today(app.tz, app.wall_clock)
    names = {row["slug"]: (calendars.css_class(row), row["name"])
             for row in calendars.listing(app.db)}
    form = pages.render(
        '<form class="searchbar" method="get" action="/hub/week/search" '
        'role="search"><label for="search-q"><span class="sr-only">Search '
        'the calendar</span><input id="search-q" type="search" name="q" '
        'value="{q}" maxlength="200" required></label><button type="submit">'
        'Search</button></form>', q=query)
    parts = [form]
    if query:
        found = occur.search(app, query, today)
        if found:
            parts.append(pages.render('<p class="counts">{n}</p><ul class='
                                      '"cal-hits">{r}</ul>', n=pages.plural(
                                          len(found), "entry", "entries"),
                                      r=pages.join(_hit(e, o, names, today)
                                                   for e, o in found)))
        else:
            parts.append(pages.paragraph("Nothing found."))
    parts.append(pages.render('<p class="entry-back"><a class="button" '
                              'href="/hub/week">Back to the week</a></p>'))
    return web.html(pages.layout("Search", pages.join(parts), current="cal"))
