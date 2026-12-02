# rooms/hub2/app/core/settingspage.py — the Settings page: one fold per
# feature (a details element headed by Feature.title), each holding that
# feature's shown values in plain words with their ranges (time fields
# are time fields, number fields carry min and max) and the feature's own
# sub-page links (Feature.settings_links). One form, one Save button: a
# closed fold's fields are sent too. After a save the page says "Saved";
# a refused save shows what was typed, opens the folds with a wrong value
# and puts one sentence at each wrong field. The time zone is shown
# read-only. A choice whose stored word is no longer one of its choices
# is drawn as its default. Secrets are never passed in.

from core import pages

SAVED = "Saved."

_ROW = """<div class="field {kind}">
<label for="{fid}">{label}</label>
{control}
<p class="hint">{hint}</p>
{error}</div>
"""

_CHECKBOX = ('<input id="{fid}" name="{name}" type="checkbox" value="on"'
             '{checked}>')
_SELECT = '<select id="{fid}" name="{name}">{options}</select>'
_OPTION = '<option value="{value}"{selected}>{label}</option>'
_TEXT = ('<input id="{fid}" name="{name}" type="text" value="{value}" '
         'maxlength="{high}">')
_TIME = ('<input id="{fid}" name="{name}" type="time" value="{value}" '
         'required>')
_NUMBER = ('<input id="{fid}" name="{name}" type="number" value="{value}" '
           'min="{low}" max="{high}" step="1" inputmode="numeric" required>')
_FOLD = """<details class="fold" id="fold-{feature}"{open}>
<summary>{title}</summary>
{rows}{links}</details>
"""
_LINKS = '<ul class="fold-links">{items}</ul>\n'
_LINK_ITEM = '<li><a href="{href}">{label}</a></li>'


def field_id(definition):
    """The HTML id of a value's control: "set-<feature>-<key>"."""
    return "set-%s-%s" % (definition.feature, definition.key)


def _control(d, value):
    name, fid = d.stored_key, field_id(d)
    if d.kind == "switch":
        checked = pages.Safe(" checked") if value == "on" else pages.Safe("")
        return pages.render(_CHECKBOX, fid=fid, name=name, checked=checked)
    if d.kind == "choice":
        options = [pages.render(_OPTION, value=choice, label=d.choice_label(
            choice), selected=pages.Safe(" selected") if choice == value
            else pages.Safe("")) for choice in d.choices]
        return pages.render(_SELECT, fid=fid, name=name,
                            options=pages.join(options))
    if d.kind == "time":
        return pages.render(_TIME, fid=fid, name=name, value=value)
    if d.kind == "text":
        return pages.render(_TEXT, fid=fid, name=name, value=value,
                            high=d.max)
    return pages.render(_NUMBER, fid=fid, name=name, value=value,
                        low=d.min, high=d.max)


def _hint(d):
    hint = d.hint
    if d.kind in ("int", "choice"):
        hint = (hint + " " if hint else "") + d.range_text().capitalize() + "."
    return hint


def _shown_value(d, values):
    """The value a row draws: a choice outside its choices shows as the
    default; nothing is written."""
    value = values.get(d.stored_key, d.default)
    if d.kind == "choice" and value not in d.choices:
        return d.default
    return value


def _row(d, values, errors):
    error = errors.get(d.stored_key)
    return pages.render(_ROW, fid=field_id(d), kind=d.kind, label=d.label,
                        control=_control(d, _shown_value(d, values)),
                        hint=_hint(d),
                        error=pages.error_line(error) if error
                        else pages.Safe(""))


def settings_links(feature):
    """A feature's own sub-page links as a list, or nothing."""
    if not feature.settings_links:
        return pages.Safe("")
    return pages.render(_LINKS, items=pages.join(
        pages.render(_LINK_ITEM, href=href, label=label)
        for label, href in feature.settings_links))


def _fold(feature, values, errors):
    rows = [_row(d, values, errors) for d in feature.settings if d.live]
    if not rows and not feature.settings_links:
        return pages.Safe("")
    wrong = any(d.stored_key in errors for d in feature.settings)
    return pages.render(_FOLD, feature=feature.name, title=feature.title,
                        open=pages.Safe(" open") if wrong else pages.Safe(""),
                        rows=pages.join(rows), links=settings_links(feature))


def _not_saved(errors):
    return pages.error_line("Not saved: %s below %s a change." % (
        pages.plural(len(errors), "field", "fields"),
        "needs" if len(errors) == 1 else "need"))


def page(features, values, tz_name, saved=False, errors=None):
    """The settings page. `values` maps a stored key to the text to show
    (the stored one, or what was typed on a refusal); `errors` maps a
    stored key to its sentence; `tz_name` is the server's zone."""
    errors = errors or {}
    parts = []
    if saved and not errors:
        parts.append(pages.notice(SAVED))
    if errors:
        parts.append(_not_saved(errors))
    folds = pages.join(_fold(f, values, errors) for f in features)
    parts.append(pages.render('<form class="settings" method="post" '
                              'action="/hub/settings">{folds}'
                              '<button type="submit" class="primary">Save'
                              '</button></form>', folds=folds))
    parts.append(pages.render('<h2>Time zone</h2><p>{tz} <span class="meta">'
                              '(set in the server\'s configuration; shown '
                              'here only)</span></p>',
                              tz=tz_name or "not set"))
    return pages.layout("Settings", pages.join(parts), current="core")
