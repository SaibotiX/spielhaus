# rooms/ai/app/core/pages.py — the AI room's page shell: escaping, the
# layout with its four tabs (Terminal, Workflows, Scratchpad, Settings), the
# login page and the error page.
#
# Templates are Python strings with {name} placeholders. render() escapes
# every value with html.escape unless it is a Safe string render() made, so
# a placeholder only ever receives escaped text. No inline style, no inline
# script, no event handler: scripts and stylesheets are files under /ai/,
# linked by the layout. Every class name starts with `ai-`. The pages are
# laid out for a phone first (one column, 44 px targets, 16 px fields).

import html
import urllib.parse

TABS = (("terminal", "Terminal", "/ai/"),
        ("workflows", "Workflows", "/ai/workflows"),
        ("scratchpad", "Scratchpad", "/ai/scratchpad"),
        ("settings", "Settings", "/ai/settings"))


class Safe(str):
    """HTML that render() produced; inserted without escaping again."""


def esc(value):
    if isinstance(value, Safe):
        return value
    return Safe(html.escape(str(value), quote=True))


class _Escaping(dict):
    def __getitem__(self, key):
        return esc(dict.__getitem__(self, key))


def render(template, **values):
    """Fill `template`, escaping every value that is not Safe."""
    return Safe(template.format_map(_Escaping(values)))


def join(parts):
    return Safe("".join(esc(part) for part in parts))


def url(path, /, **query):
    """`path` with the query pairs (None values left out) percent-quoted
    (positional only, so a query may itself be named `path`)."""
    pairs = [(k, str(v)) for k, v in query.items() if v is not None]
    if not pairs:
        return path
    return path + "?" + urllib.parse.urlencode(pairs,
                                               quote_via=urllib.parse.quote)


def options(choices, chosen):
    """<option> elements for (value, label) pairs, `chosen` selected."""
    parts = []
    for value, label in choices:
        template = ('<option value="{v}" selected>{l}</option>'
                    if value == chosen else '<option value="{v}">{l}</option>')
        parts.append(render(template, v=value, l=label))
    return join(parts)


_LAYOUT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="/ai/core/ai.css">
{styles}</head>
<body class="ai-body{wide}">
<header class="ai-header">
<h1 class="ai-title">The AI room</h1>
{logout}</header>
{tabs}{status}<main class="ai-main">
{body}</main>
{scripts}</body>
</html>
"""

_LOGOUT = """<form class="ai-logout" method="post" action="/ai/logout">
<button type="submit" class="ai-button">Log out</button>
</form>
"""


def tab_bar(current):
    items = []
    for name, label, href in TABS:
        template = ('<a class="ai-tab ai-tab-on" href="{h}" aria-current="page">{l}</a>'
                    if name == current else '<a class="ai-tab" href="{h}">{l}</a>')
        items.append(render(template, h=href, l=label))
    return render('<nav class="ai-tabs" aria-label="Sections">{i}</nav>\n',
                  i=join(items))


def layout(title, body, current=None, status_line="", said="", logout=True,
           styles=(), scripts=(), wide=False):
    """A whole page. `current` names the tab shown as open (None: no tab
    bar, as on the login page); `styles` and `scripts` are paths under
    /ai/ added after the shared stylesheet and before </body>."""
    status = ""
    if status_line or said:
        status = render('<p class="ai-status" role="status">'
                        '<span class="ai-state">{s}</span>{d}</p>\n',
                        s=status_line,
                        d=render(' <span class="ai-said">{t}</span>', t=said)
                        if said else "")
    links = join(render('<link rel="stylesheet" href="/ai/{p}">\n', p=path)
                 for path in styles)
    tags = join(render('<script src="/ai/{p}"></script>\n', p=path)
                for path in scripts)
    return render(_LAYOUT, title=title, body=body, status=status,
                  tabs=tab_bar(current) if current else "",
                  logout=render(_LOGOUT) if logout else "", styles=links,
                  scripts=tags, wide=" ai-wide" if wide else "")


_LOGIN = """<form class="ai-form" method="post" action="/ai/login">
<label for="aiPassword">Password</label>
<input id="aiPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="ai-button ai-primary">Log in</button>
</form>
"""


def login_page(sentence=""):
    parts = []
    if sentence:
        parts.append(render('<p class="ai-error" role="alert">{s}</p>\n',
                            s=sentence))
    parts.append(render(_LOGIN))
    return layout("The AI room", join(parts), logout=False)


def error_page(sentence, logout=False):
    body = render('<p class="ai-error" role="alert">{s}</p>\n'
                  '<p><a class="ai-link" href="/ai/">Back to the AI room</a></p>\n',
                  s=sentence)
    return layout("The AI room", body, logout=logout)
