# rooms/hub2/app/pemacs/shortcutpage.py — the Shortcuts page (a sub-page
# of Settings, linked from the Pemacs fold) and the JSON addresses Pemacs
# reads for its keys and its windows:
#
#   GET  /hub/settings/shortcuts        the page (`saved`, `reset`, the
#                                       trio document, version, page, and
#                                       `back`)
#   POST /hub/settings/shortcuts        save: 303 to ?saved=1, or 400 with
#                                       the page, the typed keys and each
#                                       sentence at its field
#   POST /hub/settings/shortcuts/reset  every key back: 303 to ?reset=1
#   GET  /hub/shortcuts.json            the viewer's shortcuts (each action
#                                       with its `icon`), the windows'
#                                       places (`layout`), the seconds a
#                                       notice stays (`notice_seconds`) and
#                                       `frame_tabs`, no-store
#   POST /hub/settings/viewer           the windows' places (layout.py)
#
# Every route needs the session cookie and every write the same-origin
# header (checked by the router). The page works without a script: the
# user types a key's name; with www/pemacs/hub-keytry.js (the page's own
# script, two deferred lines at the end of the content, hub-keys.js first,
# loaded on this page only) a key field records the key pressed into it
# and "Try a key" (section#try, its `data-keys` the JSON of
# shortcuts.page_json(db, "all")) shows what a key does. Every group of
# the table has its own form#keys-<group> with its own Save (a post stays
# under the form's 100 fields; the other groups keep their keys); a row
# has the action's two fields, and a row of an action that lives only in a
# mode says "In Keyboard mode" after its label (CONTEXT_WORDS). The trio
# is kept only for a document that exists and a version from 1 to its
# current one, and "Back to the file" opens the viewer on that version and
# page in the same tab; `back` passes backlink.safe_back or is dropped.
# The checks and the stored value are shortcuts.py's; this module draws
# them. Every value goes through pages.render. No log line.

import json
import re
import urllib.parse

from core import backlink, pages, routing, web
from pemacs import layout, prefs, shortcuts, store

render, join, Safe = pages.render, pages.join, pages.Safe
Route = routing.Route

BASE = "/hub/settings/shortcuts"
LEAD = ('Keys for the viewer. A single key never acts while you type in a '
        'field; the keys marked "Works in fields too" do.')
TRY_HINT = ("Click the field and press a key: the hub shows what it reads "
            "and what the key does. Ctrl+W, Ctrl+Q, Ctrl+T and Ctrl+N act "
            "in the browser itself; do not try them here.")
TRY_NOSCRIPT = "Try a key needs JavaScript."
IN_FIELDS = " Works in fields too."
IN_PANEL = " Acts only inside a window."
SCRIPT = ('<script src="/hub/pemacs/hub-keys.js?v={v}" defer></script>\n'
          '<script src="/hub/pemacs/hub-keytry.js?v={v}" defer></script>\n')
# The viewer's unprefixed page: the hub answers it with the current prefix.
VIEWER = "/hub/pdfjs/web/viewer.html"
_DIGITS = re.compile(r"[0-9]{1,12}")

_TRY = """<section id="try" data-keys="{keys}">
<label for="try-key">Try a key</label>
<input id="try-key" class="key-field" type="text" autocomplete="off" \
spellcheck="false" autocapitalize="off">
<p id="try-key-result" class="hint" role="status" aria-live="polite">{hint}\
</p>
<noscript><p class="hint">{noscript}</p></noscript>
</section>
"""
_FIELD = ('<label>{word} <input class="key-field" type="text" name="{name}" '
          'maxlength="40" autocomplete="off" spellcheck="false" '
          'autocapitalize="off" value="{value}"></label>')
_ROW = """<div class="key-row">{label}
{first}
{second}
<p class="key-default">{default}</p>
{under}</div>
"""
_HIDDEN = '<input type="hidden" name="{n}" value="{v}">'


def _one(values, name):
    found = (values or {}).get(name) or [""]
    return found[0] if isinstance(found, list) else str(found)


def _trio(db, values):
    """(document, version, page) as whole numbers when the document exists,
    the version lies from 1 to its current one and every value is a whole
    number of at most 12 digits (page at least 1), else None."""
    texts = [_one(values, name) for name in ("document", "version", "page")]
    if not all(_DIGITS.fullmatch(text) for text in texts):
        return None
    doc, version, page = (int(text) for text in texts)
    found = store.documents().get(db, doc) if page >= 1 else None
    if found is None or not 1 <= version <= found["version"]:
        return None
    return doc, version, page


def viewer_address(doc, version, page, back):
    """The viewer on a document's version and page, with `back`."""
    query = [("file", "/hub/documents/%d/file?v=%d" % (doc, version))]
    if back:
        query.append(("back", back))
    return VIEWER + "?" + urllib.parse.urlencode(
        query, quote_via=urllib.parse.quote) + "#page=%d" % page


def _back(values):
    """`back` when it passes backlink.safe_back, else ""."""
    return backlink.safe_back(_one(values, "back"), "")


def _pairs(trio, back):
    """The query pairs (and hidden fields) that carry the trio and back."""
    pairs = []
    if trio:
        pairs += list(zip(("document", "version", "page"), trio))
    if back:
        pairs.append(("back", back))
    return pairs


def _hidden(pairs):
    return join(render(_HIDDEN, n=name, v=value) for name, value in pairs)


def _back_link(trio, back):
    if trio:
        doc, version, page = trio
        href = viewer_address(doc, version, page, back)
        return render('<p><a class="button" href="{h}">Back to the file</a>'
                      '</p>\n', h=href)
    if back:
        return render('<p><a class="button" href="{h}">Back</a></p>\n',
                      h=back)
    return Safe("")


def _compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _default(action):
    """"Default: T", or "Default: Ctrl+S. Works in fields too." with a
    flag."""
    keys = list(action["keys"])
    text = "Default: " + (" or ".join(keys) if keys else "none")
    if action.get("panel"):
        return text + "." + IN_PANEL
    if action.get("fields"):
        return text + "." + IN_FIELDS
    return text


def _label(action):
    """The row's label; an action that lives only in a mode says which
    after it ("In Keyboard mode")."""
    label = render('<span class="key-label">{t}</span>', t=action["label"])
    if action["pages"] or not action["contexts"]:
        return label
    words = " · ".join(shortcuts.CONTEXT_WORDS[c] for c in action["contexts"])
    return render('<span class="key-head">{l} <span class="key-mode">{w}'
                  '</span></span>', l=label, w=words)


def _stored_notes(keys):
    """The accepted notes of the stored keys, by field name."""
    found = {}
    for action in shortcuts.ACTIONS:
        for n, key in enumerate(keys.get(action["id"], ())[:2], 1):
            note = shortcuts.notes(key)
            if note:
                found[shortcuts.field_name(action["id"], n)] = note
    return found


def _row(action, keys, values, errors, notes):
    names = [shortcuts.field_name(action["id"], n) for n in (1, 2)]
    current = list(keys.get(action["id"], ()))[:2] + ["", ""]
    # A refused post that holds either field of the action: a field it
    # left out reads as empty, as shortcuts.apply_form read it.
    posted = values is not None and any(name in values for name in names)
    shown = [values.get(name, "") if posted else current[n]
             for n, name in enumerate(names)]
    fields = [render(_FIELD, word=word, name=name, value=value)
              for word, name, value in zip(("Key", "Second key"), names,
                                           shown)]
    under = [render('<p class="error">{s}</p>', s=errors[name])
             for name in names if name in errors]
    if not under:
        under = [render('<p class="key-note">{s}</p>', s=notes[name])
                 for name in names if name in notes]
    return render(_ROW, label=_label(action), first=fields[0],
                  second=fields[1], default=_default(action),
                  under=join(under))


def _forms(keys, values, errors, notes, pairs):
    """One form a key group (form#keys-<group>, its hidden pairs and its
    own Save), so no post exceeds web.parse_query's 100 fields. A save
    stores the posted group's keys; every other action keeps its stored
    keys (shortcuts.apply_form reads only the posted fields)."""
    parts = []
    for group, heading in shortcuts.GROUPS:
        rows = [_row(action, keys, values, errors, notes)
                for action in shortcuts.ACTIONS if action["group"] == group]
        if not rows:
            continue
        parts.append(render(
            '<form class="shortcuts" id="keys-{g}" method="post" '
            'action="{a}">\n{hidden}<fieldset class="key-group"><legend>{h}'
            '</legend>\n{r}</fieldset>\n<button type="submit" '
            'class="primary">Save the shortcuts</button>\n</form>\n',
            g=group, a=BASE, hidden=_hidden(pairs), h=heading, r=join(rows)))
    return join(parts)


def render_page(db, trio=None, back="", values=None, errors=None,
                notes=None, notice=""):
    """The Shortcuts page.
    `values` maps a field name to what was typed (a refused save), `errors`
    a field name to its sentence, `notes` a field name to its note (else
    the notes of the stored keys)."""
    errors = errors or {}
    keys = shortcuts.load(db)
    if notes is None:
        notes = _stored_notes(keys)
    pairs = _pairs(trio, back)
    parts = [_back_link(trio, back)]
    if notice:
        parts.append(pages.notice(notice))
    parts.append(render('<p class="lead">{t}</p>\n', t=LEAD))
    parts.append(render(_TRY, keys=_compact(shortcuts.page_json(db, "all")),
                        hint=TRY_HINT, noscript=TRY_NOSCRIPT))
    first = next((errors[shortcuts.field_name(action["id"], n)]
                  for action in shortcuts.ACTIONS for n in (1, 2)
                  if shortcuts.field_name(action["id"], n) in errors), None)
    if first is None and errors:
        first = next(iter(errors.values()))
    if first:
        parts.append(render('<p class="error" role="alert">{s}</p>\n',
                            s=first))
    parts.append(_forms(keys, values, errors, notes, pairs))
    parts.append(render('<form class="shortcuts-reset" method="post" '
                        'action="{a}">{hidden}<button type="submit">Reset '
                        'to the defaults</button></form>\n',
                        a=BASE + "/reset", hidden=_hidden(pairs)))
    parts.append(render(SCRIPT, v=pages.ASSET_VERSION))
    return pages.layout("Shortcuts", join(parts), current="core")


def _redirect(flag, trio, back):
    query = [(flag, "1")] + _pairs(trio, back)
    return web.redirect(BASE + "?" + urllib.parse.urlencode(
        query, quote_via=urllib.parse.quote))


# --- the handlers ------------------------------------------------------------

def page(req):
    db = req.app.db
    notice = ""
    if req.arg("saved") == "1":
        notice = shortcuts.SAVED
    elif req.arg("reset") == "1":
        notice = shortcuts.RESET_DONE
    return web.html(render_page(db, _trio(db, req.query), _back(req.query),
                                notice=notice))


def save(req):
    """The keys of every action whose fields are in the post; a
    refusal stores nothing and shows the page with what was typed."""
    db = req.app.db
    form = req.form()
    trio, back = _trio(db, form), _back(form)
    errors, _notes, _changed = shortcuts.apply_form(db, form)
    if errors:
        typed = {name: _one(form, name) for name in form
                 if name.startswith(("k1_", "k2_"))}
        # notes None: the stored keys keep their notes on the 400 page.
        return web.html(render_page(db, trio, back, values=typed,
                                    errors=errors, notes=None), 400)
    return _redirect("saved", trio, back)


def reset(req):
    db = req.app.db
    form = req.form()
    shortcuts.reset(db)
    return _redirect("reset", _trio(db, form), _back(form))


def keys_json(req):
    """GET /hub/shortcuts.json: the viewer's keys, the windows' places,
    the seconds a notice stays and `frame_tabs` (a boolean: a new window
    joins the open one as a tab). The `document` the viewer sends is not
    read."""
    db = req.app.db
    return web.as_json(dict(
        shortcuts.page_json(db, "viewer"),
        layout=layout.panels_value(db),
        notice_seconds=prefs.NOTICE_SECONDS.int_value(db),
        frame_tabs=prefs.FRAME_TABS.on(db)))


def table():
    """The five rows."""
    return [
        Route("GET", BASE, page, "cookie"),
        Route("POST", BASE, save, "cookie"),
        Route("POST", BASE + "/reset", reset, "cookie"),
        Route("GET", r"/hub/shortcuts\.json", keys_json, "cookie",
              fmt="json"),
        Route("POST", r"/hub/settings/viewer", layout.post, "cookie",
              fmt="json"),
    ]
