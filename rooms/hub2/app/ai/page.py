# rooms/hub2/app/ai/page.py — the pages of the AI tab.
#
# The tab has three pages, named by a small row of tabs under the title
# as in the AI room: Terminal, Workflows, Scratchpad.
# GET /hub/ai (page): the terminal in which Claude Code runs for the hub
# (session kind "hub"), alone: no buttons and no fields around it. One
# line above it speaks only while there is something to say.
# GET /hub/ai/workflows (flows): the Workflows section (the list, Run, the
# run's state and log, Stop, New workflow).
# GET /hub/ai/scratchpad (pad): the Scratchpad section (scratchpad.section:
# the AI room's list of notes through the link, each with a Done button;
# drawn on the server, no script).
# GET /hub/ai/frame?doc=<id> (frame): the same terminal alone, no menu and
# no heading, for session kind "pdf" of that document; the PDF viewer
# shows it in an iframe inside its AI window. The document id must be
# digits (else 400); whether the document exists and is a PDF is the
# session API's answer (POST /hub/api/ai/sessions), shown on the line.
#
# The pages only draw; www/ai/terminal.js (the two terminal pages; it reads
# the mount's data-kind and data-doc) starts the session and joins its
# WebSocket, and www/ai/workflows.js fills the Workflows section. Those
# scripts and the terminal widget (www/xterm/, vendored) are linked on
# these pages only, never through the feature's list that every page
# links. The terminal pages answer with core's terminal policy
# (web.terminal_csp): inline styles (xterm sets them) and wss://<Host>, which
# some browsers need for the WebSocket.

import re

from core import pages, web

from ai import scratchpad

# The widget first, then the page's own files.
STYLES = ("xterm/xterm.css", "ai/ai.css")
SCRIPTS = ("xterm/xterm.js", "xterm/addon-fit.js", "ai/terminal.js")

_DOC = re.compile(r"[0-9]{1,12}")

TABS = (("terminal", "Terminal", "/hub/ai"),
        ("workflows", "Workflows", "/hub/ai/workflows"),
        ("scratchpad", "Scratchpad", "/hub/ai/scratchpad"))

_TAB = '<a class="ai-tab" href="{href}">{label}</a>'
_TAB_ON = '<a class="ai-tab" href="{href}" aria-current="page">{label}</a>'

_TERMINAL = """<p class="hub-line" id="aiTermState" role="status" \
aria-live="polite">Starting Claude…</p>
<div class="ai-term" id="aiTerm" data-kind="{kind}" data-doc="{doc}"></div>
<noscript><p>The terminal needs JavaScript.</p></noscript>
"""

_FLOWS = """<section class="ai-flows" id="aiFlows" \
aria-labelledby="aiFlowsHead">
<h2 id="aiFlowsHead">Workflows</h2>
<p>A workflow does one job over many files with Claude, step by step. \
Claude in the Terminal tab builds and changes workflows when you ask: \
“Make a workflow that …”.</p>
<p class="hub-line" id="aiFlowState" role="status" aria-live="polite">\
</p>
<ul class="documents ai-flow-list" id="aiFlowList"></ul>
<div class="card ai-run" id="aiRun" hidden>
<p id="aiRunWhat"></p>
<pre class="ai-log" id="aiRunLog"></pre>
<p><button type="button" id="aiRunStop" hidden>Stop</button></p>
</div>
<form class="ai-new" id="aiFlowNew">
<label for="aiFlowName">New workflow</label>
<input id="aiFlowName" name="name" type="text" required maxlength="64" \
pattern="[A-Za-z0-9_][A-Za-z0-9._\\-]{{0,63}}" autocomplete="off" \
autocapitalize="off" spellcheck="false">
<p class="hint">A name of letters, digits, dot, dash and underscore. Then \
ask Claude in the Terminal tab to fill it in.</p>
<button type="submit">Make it</button>
</form>
</section>
"""

_FRAME = """<!doctype html>
<html lang="en" class="ai-frame-root">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, \
viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="referrer" content="same-origin">
<title>AI terminal · Hub</title>
{links}</head>
<body class="page-ai ai-frame">
<main id="main">
{content}</main>
</body>
</html>
"""

_STYLE = '<link rel="stylesheet" href="{href}">\n'
_SCRIPT = '<script src="{src}" defer></script>\n'


def _links(styles, scripts):
    parts = [pages.render(_STYLE, href=pages.asset_url(p)) for p in styles]
    parts += [pages.render(_SCRIPT, src=pages.asset_url(p)) for p in scripts]
    return pages.join(parts)


def _answer(req, html):
    """The page with the terminal policy for the request's Host."""
    resp = web.html(html)
    resp.csp = web.terminal_csp(req.headers.get("Host"))
    return resp


def _terminal(kind, doc=""):
    return pages.render(_TERMINAL, kind=kind, doc=doc)


def _tabs(current):
    links = pages.join(pages.render(_TAB_ON if key == current else _TAB,
                                    href=href, label=label)
                       for key, label, href in TABS)
    return pages.render('<nav class="ai-tabs" aria-label="AI">{links}</nav>'
                        '\n', links=links)


def _page(current, content, styles, scripts):
    """One page of the tab. The shell has no per-page assets: these go in
    before </head>, after the shell's own, so they run after core/hub.js."""
    html = pages.layout("AI", pages.join([_tabs(current), content]),
                        current="ai")
    return html.replace("</head>", _links(styles, scripts) + "</head>", 1)


def page(req):
    """GET /hub/ai: the hub's terminal, alone."""
    html = _page("terminal", _terminal("hub"), STYLES, SCRIPTS)
    html = html.replace('<body class="page-ai">',
                        '<body class="page-ai ai-terminal-page">', 1)
    return _answer(req, html)


def flows(req):
    """GET /hub/ai/workflows: the Workflows section."""
    return web.html(_page("workflows", pages.render(_FLOWS), ("ai/ai.css",),
                          ("ai/workflows.js",)))


def pad(req):
    """GET /hub/ai/scratchpad: the Scratchpad section."""
    return web.html(_page("scratchpad", scratchpad.section(req.app),
                          ("ai/ai.css",), ()))


def frame(req):
    """GET /hub/ai/frame?doc=<id>: the terminal of one PDF's session,
    alone, to sit in the viewer's iframe; 400 unless the id is digits."""
    doc = req.arg("doc")
    if not _DOC.fullmatch(doc):
        raise web.HttpError(400, sentence="This window needs the number of "
                                          "a PDF in the hub.")
    links = _links(("core/style.css",) + STYLES, SCRIPTS)
    html = pages.render(_FRAME, links=links,
                        content=_terminal("pdf", str(int(doc))))
    return _answer(req, html)
