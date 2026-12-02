# rooms/hub2/app/cal/weekentry.py — the add page ("New entry") and an
# entry's page (titled with the entry's title). Both hold one form:
# Title, Calendar, Date, "Whole day", From, To, Last day, Place, Notes, a
# Repeat fold (how often, every N, weekdays, until or N times) and Save;
# the page of a date of a series asks which dates a change applies to
# (only this one, this and the following ones, all) and has the same
# choice on Delete. The forms post `back` (checked again on the server).
# A refused form shows every typed value, a list of what is wrong at the
# top and one sentence at each wrong field. Where :has() works, week.css
# hides From and To while "Whole day" is ticked. Works without
# a script; every value passes pages.render; no inline style.

from core import pages

from cal import rules, weekforms

LABELS = {"title": "Title", "calendar": "Calendar", "date": "Date",
          "start": "From", "end": "To", "end_date": "Last day (optional)",
          "place": "Place", "notes": "Notes", "repeat": "Repeats",
          "interval": "Every", "until": "Until (optional)",
          "count": "Or this many times (optional)", "weekdays": "On"}
REPEAT_WORDS = {"": "Does not repeat", "daily": "Every day",
                "weekly": "Every week", "monthly": "Every month",
                "yearly": "Every year"}
SCOPE_WORDS = {"one": "Only this date", "following":
               "This and the following dates", "all": "All dates"}
_FORM = """<form class="entry-form" method="post" action="{action}">
<input type="hidden" name="back" value="{back}">{day}
{title}{calendar}{date}
<label class="check entry-whole"><input type="checkbox" name="all_day" \
{checked}> Whole day</label>
<div class="pair entry-times">{start}{end}</div>
{end_date}{place}{notes}{repeat}{scope}
<button type="submit" class="primary">Save</button>
</form>
"""
_FIELD = """<div class="entry-field"><label for="f-{name}">{label}</label>
<input id="f-{name}" name="{name}" type="{kind}" value="{value}"{extra}\
{invalid}>{error}</div>
"""
_ERROR = '<p class="field-error" id="e-{name}">{m}</p>'


def _error(name, errors):
    if name not in errors:
        return pages.Safe("")
    return pages.render(_ERROR, name=name, m=errors[name])


def _invalid(name, errors):
    if name not in errors:
        return pages.Safe("")
    return pages.render(' aria-invalid="true" aria-describedby="e-{n}"',
                        n=name)


def _field(name, kind, values, errors, extra=""):
    return pages.render(_FIELD, name=name, label=LABELS[name], kind=kind,
                        value=values.get(name) or "",
                        extra=pages.Safe(extra), error=_error(name, errors),
                        invalid=_invalid(name, errors))


def _selected(flag):
    return pages.Safe(" selected") if flag else pages.Safe("")


def _checked(flag):
    return pages.Safe(" checked") if flag else pages.Safe("")


def _calendar_select(rows, values, errors):
    chosen = values.get("calendar") or ""
    options = [pages.render('<option value="{v}"{s}>{n}</option>',
                            v=row["slug"], s=_selected(row["slug"] == chosen),
                            n=row["name"]) for row in rows]
    return pages.render(
        '<div class="entry-field"><label for="f-calendar">Calendar</label>'
        '<select id="f-calendar" name="calendar" required{i}>{o}</select>{e}'
        '</div>\n', o=pages.join(options), i=_invalid("calendar", errors),
        e=_error("calendar", errors))


def _notes(values, errors):
    return pages.render(
        '<div class="entry-field"><label for="f-notes">Notes</label>'
        '<textarea id="f-notes" name="notes" rows="3" maxlength="2000"{i}>'
        '{v}</textarea>{e}</div>\n', v=values.get("notes") or "",
        i=_invalid("notes", errors), e=_error("notes", errors))


def _repeat(values, errors):
    """The Repeat fold: open when the entry repeats or a value is wrong."""
    chosen = values.get("repeat") or ""
    options = pages.join(pages.render('<option value="{v}"{s}>{w}</option>',
                                      v=key, s=_selected(key == chosen),
                                      w=REPEAT_WORDS[key])
                         for key in weekforms.REPEATS)
    ticked = set(values.get("wd") or [])
    days = pages.join(pages.render(
        '<label class="check"><input type="checkbox" name="wd" value="{v}"'
        '{c}> {n}</label>', v=str(index), c=_checked(str(index) in ticked),
        n=name) for index, name in enumerate(rules.WEEKDAY_NAMES))
    wrong = any(name in errors for name in ("repeat", "interval", "until",
                                            "count", "weekdays"))
    return pages.render(
        '<details class="entry-repeat"{open}><summary>Repeat</summary>\n'
        '<div class="entry-field"><label for="f-repeat">Repeats</label>'
        '<select id="f-repeat" name="repeat"{ri}>{options}</select>{re}'
        '</div>\n{interval}<fieldset class="entry-days"><legend>On these '
        'weekdays (weekly)</legend>{days}</fieldset>\n{until}{count}'
        '<p class="hint">Without a last date or a number it repeats '
        'without end. A monthly date the month lacks (the 31st) is '
        'skipped.</p></details>\n',
        open=pages.Safe(" open") if chosen or wrong else pages.Safe(""),
        options=options, ri=_invalid("repeat", errors),
        re=_error("repeat", errors),
        interval=_field("interval", "number", values, errors,
                        ' min="1" max="99" inputmode="numeric"'),
        days=days, until=_field("until", "date", values, errors),
        count=_field("count", "number", values, errors,
                     ' min="1" max="1000" inputmode="numeric"'))


def _scope(name, chosen):
    """The choice which dates of a series a change or delete applies to."""
    return pages.render(
        '<fieldset class="entry-scope"><legend>Apply to</legend>{r}'
        '</fieldset>\n', r=pages.join(pages.render(
            '<label class="check"><input type="radio" name="{n}" value="{v}"'
            '{c}> {w}</label>', n=name, v=key, c=_checked(key == chosen),
            w=SCOPE_WORDS[key]) for key in weekforms.SCOPES))


def errors_list(errors):
    """The list of what is wrong, at the top of a refused form."""
    if not errors:
        return pages.Safe("")
    order = [name for name in weekforms.FIELDS if name in errors]
    order += sorted(name for name in errors if name not in order)
    return pages.render(
        '<div class="error entry-errors" role="alert"><p>Nothing was saved. '
        'Please check:</p><ul>{r}</ul></div>\n', r=pages.join(
            pages.render('<li><a href="#f-{n}">{l}</a>: {s}</li>',
                         n=name if name in LABELS else "title",
                         l=LABELS.get(name, "Form"), s=errors[name])
            for name in order))


def form_html(action, calendar_rows, values, errors, back, autofocus=False,
              day=None, scope=None):
    """The entry form with `values` (texts) and `errors` (field ->
    sentence); `day` (the date of a series) adds the scope choice."""
    day_input = pages.render('<input type="hidden" name="d" value="{d}">',
                             d=day) if day else pages.Safe("")
    return pages.join([errors_list(errors), pages.render(
        _FORM, action=action, back=back, day=day_input,
        title=_field("title", "text", values, errors,
                     ' maxlength="200" required' +
                     (" autofocus" if autofocus else "")),
        calendar=_calendar_select(calendar_rows, values, errors),
        date=_field("date", "date", values, errors, " required"),
        checked=_checked(values.get("all_day") == "on"),
        start=_field("start", "time", values, errors),
        end=_field("end", "time", values, errors),
        end_date=_field("end_date", "date", values, errors),
        place=_field("place", "text", values, errors, ' maxlength="200"'),
        notes=_notes(values, errors), repeat=_repeat(values, errors),
        scope=_scope("scope", scope or "one") if day else pages.Safe(""))])


def _back_link(back):
    return pages.render('<p class="entry-back"><a class="button" '
                        'href="{h}">Back to the week</a></p>', h=back)


def new_page(calendar_rows, values, errors, back):
    """The add page ("New entry")."""
    if not calendar_rows:
        content = pages.render(
            '<p>There is no calendar yet. Add one under <a href='
            '"/hub/week/calendars">Calendars</a> first.</p>')
    else:
        content = form_html("/hub/week/entries", calendar_rows, values,
                            errors, back, autofocus=not errors)
    return pages.layout("New entry", pages.join([content, _back_link(back)]),
                        current="cal")


def entry_page(event, occ, calendar_rows, values, errors, back, scope=None):
    """An entry's page: its form, Delete and the way back."""
    uid = event["uid"]
    day = occ["day"].isoformat() if occ["repeating"] else None
    action = pages.url("week", "entries", uid, "edit")
    lead = rules.describe(event["rule_value"], event["until_value"])
    if occ["repeating"]:
        lead = "%s. This page shows the date of %s." % (
            lead, pages.day_label(occ["day"]))
    delete = pages.render(
        '<form class="entry-delete" method="post" action="{a}" '
        'data-confirm="Delete this entry?">'
        '<input type="hidden" name="back" value="{b}">{d}{s}'
        '<button type="submit" class="danger">Delete</button></form>\n',
        a=pages.url("week", "entries", uid, "delete"), b=back,
        d=pages.render('<input type="hidden" name="d" value="{d}">', d=day)
        if day else pages.Safe(""),
        s=_scope("scope", "one") if day else pages.Safe(""))
    export = pages.render('<p class="entry-back"><a href="{h}">Export this '
                          'calendar (.ics)</a></p>', h=pages.url(
                              "week", "calendars", event["calendar"],
                              "export.ics"))
    return pages.layout(event["title"] or "(no title)", pages.join([
        form_html(action, calendar_rows, values, errors, back, day=day,
                  scope=scope), delete, _back_link(back), export]),
        current="cal", lead=lead)
