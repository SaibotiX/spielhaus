# rooms/hub2/app/core/pages.py — the hub's HTML shell, escaping helpers and
# the menu.
#
# Templates are Python strings with {name} placeholders. render() escapes
# every value with html.escape unless the value is a Safe string that
# render() itself produced, so a placeholder can only ever receive escaped
# text. URLs built from data go through url(), which quotes each segment.
# No page carries an inline style, an inline script or an event handler;
# every stylesheet and script is a file under www/<folder>/, linked from
# the shell with ?v=<ASSET_VERSION> (the code hash's first 12 characters),
# so a deployment changes every address and a browser never mixes new HTML
# with an old script.
#
# The shell (menu, stylesheets, scripts) is built from the loaded features
# (Shell.from_features). main.py records, per thread, the app and the
# address of the request being answered (set_request), so layout() uses
# the shell of the app that answers; outside a request it uses the shell
# of the app made last (or the bare default before any app exists).
# request_path() hands the address on unchecked: a caller passes it
# through backlink.safe_back.

import datetime
import hashlib
import html
import threading
import urllib.parse


class Safe(str):
    """HTML that render() produced; inserted without escaping again."""


def esc(value):
    """Escape one value for HTML text or a quoted attribute."""
    if isinstance(value, Safe):
        return value
    return Safe(html.escape(str(value), quote=True))


class _Escaping(dict):
    def __missing__(self, key):
        raise KeyError(key)

    def __getitem__(self, key):
        return esc(dict.__getitem__(self, key))


def render(template, **values):
    """Fill `template`, escaping every value that is not Safe."""
    return Safe(template.format_map(_Escaping(values)))


def join(parts):
    """Concatenate rendered fragments into one Safe string."""
    return Safe("".join(esc(part) for part in parts))


def url(*segments, query=None):
    """A hub URL from path segments taken from data, each percent-quoted,
    and an optional dict or list of query pairs."""
    path = "/hub/" + "/".join(urllib.parse.quote(str(s), safe="")
                              for s in segments)
    if query:
        path += "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    return path


# --- asset addresses -----------------------------------------------------------

# The app sets it at start from the code hash; pages rendered without an
# app say "dev".
ASSET_VERSION = "dev"


def set_asset_version(code_hash):
    global ASSET_VERSION
    text = "".join(ch for ch in str(code_hash or "") if ch in
                   "0123456789abcdef")[:12]
    ASSET_VERSION = text or "dev"


def asset_url(path):
    """The versioned address of a www file: "cal/week.css" ->
    "/hub/cal/week.css?v=<ASSET_VERSION>"."""
    return "/hub/" + path + "?v=" + ASSET_VERSION


# --- the shell ---------------------------------------------------------------------

class Shell:
    """What every page links: the menu entries (key, label, href), the
    stylesheets and the scripts (www paths)."""

    def __init__(self, menu=(), styles=("core/style.css",),
                 scripts=("core/hub.js",)):
        self.menu = tuple(menu)
        self.styles = tuple(styles)
        self.scripts = tuple(scripts)

    @classmethod
    def from_features(cls, features):
        """The menu in feature order with core's entry (Settings) last;
        the styles and scripts in feature order."""
        entries = [(f.name, f.menu[0], f.menu[1]) for f in features
                   if f.menu and f.name != "core"]
        entries += [(f.name, f.menu[0], f.menu[1]) for f in features
                    if f.menu and f.name == "core"]
        styles = [path for f in features for path in f.styles]
        scripts = [path for f in features for path in f.scripts]
        return cls(entries, styles, scripts)


_DEFAULT = {"shell": Shell()}
_REQUEST = threading.local()


def set_default_shell(shell):
    """The shell used outside a request (the app made last sets it)."""
    _DEFAULT["shell"] = shell


def set_request(app, path):
    """main.py: the app answering on this thread and the raw address
    (path and query) of the GET request, or (None, None) when done."""
    _REQUEST.app = app
    _REQUEST.path = path


def set_request_path(path):
    """Only the address (a write answers with path None)."""
    _REQUEST.path = path


def request_path():
    """The address set_request recorded for this thread, or None;
    unchecked: a caller passes it through backlink.safe_back."""
    return getattr(_REQUEST, "path", None)


def current_shell():
    app = getattr(_REQUEST, "app", None)
    shell = getattr(app, "shell", None)
    return shell if shell is not None else _DEFAULT["shell"]


_BASE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, \
viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="referrer" content="same-origin">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Hub">
<title>{title} · Hub</title>
{links}</head>
<body class="page-{page}">
{header}<main id="main">
<h1>{title}</h1>
{lead}{content}
</main>
</body>
</html>
"""

_STYLE = '<link rel="stylesheet" href="{href}">\n'
_SCRIPT = '<script src="{src}" defer></script>\n'

_HEADER = """<header class="top">
<nav class="menu" aria-label="Hub">{links}</nav>
{add}<form class="logout" method="post" action="/hub/logout">\
<button type="submit">Log out</button></form>
</header>
"""

_ADD = '<a class="button add" href="{href}">{label}</a>\n'
_LINK = '<a href="{href}">{label}</a>'
_LINK_MARKED = '<a href="{href}" aria-current="page">{label}</a>'


def _links(shell):
    parts = [render(_STYLE, href=asset_url(p)) for p in shell.styles]
    parts += [render(_SCRIPT, src=asset_url(p)) for p in shell.scripts]
    return join(parts)


def _menu(shell, current):
    """The menu links; the entry of the feature `current` is marked
    aria-current="page"."""
    return join(render(_LINK_MARKED if key == current else _LINK,
                       href=href, label=label)
                for key, label, href in shell.menu)


def layout(title, content, current=None, menu=True, lead="", add=None):
    """The base page: title, the menu (the entry of feature `current`
    marked), an optional header button `add` = (label, href) before Log
    out, the logout form, and the content. `lead` is one quiet line under
    the title. menu=False draws no header (the login page)."""
    shell = current_shell()
    header = Safe("")
    if menu:
        add_html = render(_ADD, label=add[0], href=add[1]) if add \
            else Safe("")
        header = render(_HEADER, links=_menu(shell, current), add=add_html)
    lead_html = render('<p class="lead">{t}</p>', t=lead) if lead \
        else Safe("")
    return render(_BASE, title=title, links=_links(shell), header=header,
                  content=content, page=current or "plain", lead=lead_html)


_EDIT_BLOCK = """<details class="edit-block"{open}><summary>\
{label}</summary>
{form}</details>
"""


def edit_block(summary, form_html, open=False):
    """A record's edit fold: a details element whose summary reads
    `summary` and whose body is the
    record's form. `open` renders it opened (a refused save shows the form
    again with what was typed). A details element toggles without script,
    so the form is reachable without a script."""
    return render(_EDIT_BLOCK, open=Safe(" open") if open else Safe(""),
                  label=summary, form=form_html)


def paragraph(text):
    return render("<p>{text}</p>", text=text)


def notice(text):
    """A banner that stays on the page (a save's or an upload's result)."""
    return render('<p class="notice" role="status">{text}</p>', text=text)


def error_line(text):
    """A refusal's sentence on a page (the same form as the error page)."""
    return render('<p class="error" role="alert">{text}</p>', text=text)


# --- words ----------------------------------------------------------------

def plural(number, one, many):
    """"1 file", "3 files"."""
    return "%d %s" % (number, one if number == 1 else many)


def and_list(parts):
    """"a", "a and b", "a, b and c"."""
    parts = list(parts)
    if len(parts) < 2:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
           "Oct", "Nov", "Dec")


def day_label(day):
    """A date (or its ISO text) as "Mon 20 May", in English whatever the
    server's locale."""
    if isinstance(day, str):
        day = datetime.date.fromisoformat(day[:10])
    return "%s %d %s" % (_DAYS[day.weekday()], day.day, _MONTHS[day.month - 1])


_LOGIN = """<form class="login card" method="post" action="/hub/login">
<label for="password">Password</label>
<input id="password" name="password" type="password"
 autocomplete="current-password" required autofocus>
<button type="submit" class="primary">Log in</button>
</form>
"""


def login_page(message=""):
    content = [render(_LOGIN)]
    if message:
        content.insert(0, error_line(message))
    return layout("Log in", join(content), menu=False)


def error_page(status, sentence, menu=True, back=None):
    """A refusal's page: the sentence and a way back, to `back` (a path
    the caller checked) when given, else to the Week."""
    if back:
        link = render('<p><a class="button" href="{h}">Back</a></p>', h=back)
    else:
        link = render('<p><a class="button" href="/hub/week">Back to '
                      'the week</a></p>')
    return layout("Error %d" % status, join([error_line(sentence), link]),
                  menu=menu)


# --- the return address --------------------------------------------------
# with_back() appends the page a link was shown on; item_anchor() names an
# item's row on a list page; with_anchor() is the address a write returns
# to: the checked `back` plus that row's anchor. The allow-list itself is
# backlink.safe_back.

def with_back(address, back):
    """`address` with `back=<page>` appended (percent-encoded), or
    `address` when `back` is empty."""
    if not back:
        return address
    sep = "&" if "?" in address else "?"
    return address + sep + "back=" + urllib.parse.quote(back, safe="")


def item_anchor(uid):
    """The anchor of an item's row on a list page: `i-` plus the first 16
    hex characters of SHA-256 of the UID, never the UID itself."""
    return "i-" + hashlib.sha256(str(uid).encode("utf-8")).hexdigest()[:16]


def with_anchor(back, uid):
    """`back` (already checked) with `#` and the item's anchor."""
    return back.split("#", 1)[0] + "#" + item_anchor(uid)
