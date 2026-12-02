# rooms/hub2/app/cal/calpages.py — the calendars page and its forms:
#   GET  /hub/week/calendars                     the list, in order: each
#        with its dot, name, how many entries, whether it is hidden, Up and
#        Down, Show or Hide, an Edit fold (name, colour), its export, and a
#        Delete form that asks for the hub password again; the add form
#   POST /hub/week/calendars                     a new calendar
#   POST /hub/week/calendars/<slug>/edit         name and colour
#   POST /hub/week/calendars/<slug>/hide|show    off or on the Week
#   POST /hub/week/calendars/<slug>/up|down      the order
#   POST /hub/week/calendars/<slug>/delete       (cookie+password) it and
#                                                its entries
#   GET  /hub/cal/calendars.css                  the colours (no login: it
#                                                holds row numbers and
#                                                colours only)
# A refused form comes back (400) with what was typed and its sentence.
# Every value passes pages.render; no inline style; no script needed.

from core import pages, web

from cal import calendars, prefs

HOME = "/hub/week/calendars"
_ROW = """<li class="cl-row {cls}" id="cal-{slug}"><div class="cl-line">\
<span class="dot" aria-hidden="true"></span> <span class="title">{name}\
</span> <span class="meta">{facts}</span></div>
<div class="cl-actions">{up}{down}{toggle}<a class="button" href="{export}">\
Export</a></div>
{edit}</li>
"""
_POST_BUTTON = ('<form class="cl-inline" method="post" action="{a}">'
                '<button type="submit"{d}>{w}</button></form>')
_EDIT = """<form class="cl-form" method="post" action="{action}">
{error}<label>Name <input name="name" value="{name}" maxlength="60" \
required></label>
<label class="cl-colour">Colour <input name="colour" type="color" \
value="{colour}" required></label>
<button type="submit" class="primary">Save</button>
</form>
<form class="cl-form cl-delete" method="post" action="{delete}" \
data-confirm="Delete {name} and its entries?">
<p>{summary}</p>
<label>Hub password <input name="password" type="password" required \
autocomplete="current-password"></label>
<button type="submit" class="danger">Delete {name}</button>
</form>
"""
_ADD = """<form class="cl-form cl-add" id="new-calendar" method="post" \
action="/hub/week/calendars">
<h2>Add a calendar</h2>
{error}<label>Name <input name="name" value="{name}" maxlength="60" \
required></label>
<label class="cl-colour">Colour <input name="colour" type="color" \
value="{colour}" required></label>
<button type="submit" class="primary">Add</button>
</form>
"""
_ERROR = '<p class="field-error" role="alert">{m}</p>\n'


def _button(action, words, disabled=False):
    return pages.render(_POST_BUTTON, a=action, w=words,
                        d=pages.Safe(" disabled") if disabled
                        else pages.Safe(""))


def _summary(count):
    if not count:
        return "The calendar is empty."
    return "This deletes %s with it." % pages.plural(count, "entry",
                                                     "entries")


def _row(row, index, total, count, default, error=None, typed=None):
    slug = row["slug"]
    typed = typed or {}
    facts = [pages.plural(count, "entry", "entries")]
    if row["hidden"]:
        facts.append("hidden on the Week")
    if slug == default:
        facts.append("new entries go here")
    form = pages.render(
        _EDIT, action=pages.url("week", "calendars", slug, "edit"),
        delete=pages.url("week", "calendars", slug, "delete"),
        error=pages.render(_ERROR, m=error) if error else pages.Safe(""),
        name=typed.get("name", row["name"]),
        colour=calendars.colour_value(typed.get("colour", row["colour"])),
        summary=_summary(count))
    return pages.render(
        _ROW, cls=calendars.css_class(row), slug=slug, name=row["name"],
        facts=", ".join(facts),
        up=_button(pages.url("week", "calendars", slug, "up"), "Up",
                   index == 0),
        down=_button(pages.url("week", "calendars", slug, "down"), "Down",
                     index == total - 1),
        toggle=_button(pages.url("week", "calendars", slug,
                                 "show" if row["hidden"] else "hide"),
                       "Show" if row["hidden"] else "Hide"),
        export=pages.url("week", "calendars", slug, "export.ics"),
        edit=pages.edit_block("Edit", form, open=bool(error)))


def page(app, slug=None, error=None, typed=None):
    """The calendars page; `slug` names the calendar whose edit was
    refused (None with an error: the add form was)."""
    rows = calendars.listing(app.db)
    numbers = calendars.counts(app.db)
    default = prefs.default_calendar(app)
    items = [_row(row, index, len(rows), numbers.get(row["slug"], 0),
                  default, error if row["slug"] == slug else None,
                  typed if row["slug"] == slug else None)
             for index, row in enumerate(rows)]
    adding = error is not None and slug is None
    typed = typed or {}
    parts = [pages.paragraph("Every entry belongs to a calendar and takes "
                             "its colour. A hidden calendar's entries stay "
                             "off the Week but are found by the search."),
             pages.render('<ul class="cl-list">{i}</ul>', i=pages.join(items))
             if items else pages.paragraph("No calendar yet; add one."),
             pages.render(_ADD, name=typed.get("name", "") if adding else "",
                          colour=calendars.colour_value(
                              typed.get("colour", calendars.DEFAULT_COLOUR)
                              if adding else calendars.DEFAULT_COLOUR),
                          error=pages.render(_ERROR, m=error) if adding
                          else pages.Safe("")),
             pages.render('<p class="entry-back"><a class="button" '
                          'href="/hub/week">Back to the week</a> <a href='
                          '"/hub/settings#fold-cal">Calendar settings</a>'
                          '</p>')]
    return pages.layout("Calendars", pages.join(parts), current="cal")


def _first(form, name):
    return (form.get(name) or [""])[0]


def _known(req):
    row = calendars.get(req.app.db, req.params["slug"])
    if row is None:
        raise web.HttpError(404)
    return row


def _typed(form):
    return {"name": _first(form, "name"), "colour": _first(form, "colour")}


def listing(req):
    return web.html(page(req.app))


def create(req):
    form = req.form()
    try:
        slug = calendars.create(req.app.db, _first(form, "name"),
                                _first(form, "colour"), req.app.wall_clock())
    except calendars.Invalid as error:
        return web.html(page(req.app, None, error.sentence(), _typed(form)),
                        400)
    return web.redirect(HOME + "#cal-" + slug)


def edit(req):
    row = _known(req)
    form = req.form()
    try:
        calendars.edit(req.app.db, row["slug"], _first(form, "name"),
                       _first(form, "colour"))
    except calendars.Invalid as error:
        return web.html(page(req.app, row["slug"], error.sentence(),
                             _typed(form)), 400)
    return web.redirect(HOME + "#cal-" + row["slug"])


def hide(req):
    row = _known(req)
    calendars.set_hidden(req.app.db, row["slug"], True)
    return web.redirect(HOME + "#cal-" + row["slug"])


def show(req):
    row = _known(req)
    calendars.set_hidden(req.app.db, row["slug"], False)
    return web.redirect(HOME + "#cal-" + row["slug"])


def up(req):
    row = _known(req)
    calendars.move(req.app.db, row["slug"], -1)
    return web.redirect(HOME + "#cal-" + row["slug"])


def down(req):
    row = _known(req)
    calendars.move(req.app.db, row["slug"], 1)
    return web.redirect(HOME + "#cal-" + row["slug"])


def delete(req):
    """main.py checked the password before this runs."""
    row = _known(req)
    try:
        calendars.delete(req.app.db, row["slug"])
    except calendars.Invalid as error:
        return web.html(page(req.app, row["slug"], error.sentence()), 400)
    return web.redirect(HOME)


def css(req):
    """The colours; never cached, so a new colour shows at once."""
    text = calendars.css(req.app.db)
    resp = web.Response(200, text.encode("utf-8"), "text/css; charset=utf-8")
    return resp.add("Cache-Control", "no-store")
