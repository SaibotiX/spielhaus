# rooms/ai/app/core/settingspage.py — the Settings tab and the room's status
# API: Claude Code's pinned version and fetch state, the login state, the
# PDF helper, the default model and effort for jobs, how many jobs run at a
# time, and the running terminals with a button to end each. GET /ai/api/status is what wire.sh and the hub read;
# POST /ai/api/fetch starts a pinned fetch (the host never fetches: its
# address would show); GET /ai/api/claude/version runs `claude --version`
# inside the room.

import re

from core import db as dbmod
from core import pages
from core.pages import join, render
from core.web import HttpError, Route, json_response, page_response, redirect
from runner import cli
from terminal import sessions as sessmod

VERSION_RE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,6}")
MODELS = (("", "Claude Code's default"), ("sonnet", "Sonnet"), ("opus", "Opus"),
          ("haiku", "Haiku"))
EFFORTS = (("low", "Low"), ("medium", "Medium"), ("high", "High"),
           ("xhigh", "Very high"), ("max", "Maximum"))
SAID = {
    "saved": "Saved.",
    "bad_setting": "That setting has no such choice.",
    "fetching": "The download started; this page shows its progress.",
    "verified": "It is fetched and verified already.",
    "not_pinned": "There is no pin for that download.",
    "no_claude": "Claude Code is not installed yet.",
    "version_bad": "Claude Code did not answer with a version.",
    "ended": "That terminal is being ended.",
}


def fetch_words(install, label, total_mb):
    status = install.status()
    fetch = status["fetch"]
    if status["verified"]:
        return "%s: fetched and verified." % label
    if fetch["state"] in ("fetching", "verifying"):
        got = int(fetch.get("bytes") or 0) // 1000000
        total = int(fetch.get("total") or 0) // 1000000 or total_mb
        return "%s: being fetched, %d of %d MB." % (label, got, total)
    if fetch["state"] == "failed":
        return "%s: the last fetch failed: %s" % (label, fetch.get("error") or "no reason given")
    if not status["pinned"]:
        return "%s: no pin is set." % label
    return "%s: not fetched yet." % label


def login_words(login):
    if login is True:
        return "Logged in to claude.ai."
    if login is False:
        return ("Not logged in yet: open the Terminal tab, type claude and "
                "follow the steps (it shows a link to open and asks for a code).")
    return "The login state cannot be read right now."


_PAGE = """<section class="ai-card">
<h2 class="ai-heading">Claude Code</h2>
<p id="aiClaudeState" data-verified="{verified}">{claude}</p>
<p class="ai-note">Pinned version {version}. The room downloads it itself through the VPN
and checks its fingerprint before it is used.</p>
<form class="ai-small" method="post" action="/ai/settings/fetch">
<input type="hidden" name="what" value="claude">
<button type="submit" class="ai-button">Fetch Claude Code</button>
</form>
<form class="ai-small" method="post" action="/ai/settings/version">
<button type="submit" class="ai-button">Check the installed version</button>
</form>
<p id="aiLogin">{login}</p>
</section>
<section class="ai-card">
<h2 class="ai-heading">PDF helper</h2>
<p id="aiPdfState">{pdf}</p>
<p class="ai-note">Workflows that read PDF pages need it (PyMuPDF, pinned like Claude Code).</p>
<form class="ai-small" method="post" action="/ai/settings/fetch">
<input type="hidden" name="what" value="pymupdf">
<button type="submit" class="ai-button">Fetch the PDF helper</button>
</form>
</section>
<section class="ai-card">
<h2 class="ai-heading">The job API (for scripts)</h2>
<form class="ai-form" method="post" action="/ai/settings">
<label for="aiModel">Model</label>
<select id="aiModel" name="default_model">{models}</select>
<label for="aiEffort">Effort (higher thinks longer)</label>
<select id="aiEffort" name="default_effort">{efforts}</select>
<label for="aiJobs">Questions answered at the same time</label>
<select id="aiJobs" name="jobs_at_a_time">{jobs}</select>
<button type="submit" class="ai-button ai-primary">Save these settings</button>
</form>
<p class="ai-note">Answers count against your claude.ai plan's usage limits; nothing is
billed per answer.</p>
</section>
<section class="ai-card">
<h2 class="ai-heading">Running terminals</h2>
<p class="ai-note">At most {max} run at a time: the Terminal tab's shell (main) and the ones
the hub started (hub for its AI page, pdf-… for a PDF's AI window). Ending one closes
whatever runs in it.</p>
{terminals}</section>
"""

_TERMINAL = """<form class="ai-small" method="post" action="/ai/terminal/end">
<input type="hidden" name="name" value="{name}">
<button type="submit" class="ai-button">End {name}</button>
</form>
"""


def terminal_list(app):
    names = [item["name"] for item in app.terminals.list()]
    if not names:
        return render('<p id="aiTerminals">None is running.</p>\n')
    return join(render(_TERMINAL, name=name) for name in names)


def settings_page(app, req):
    said = SAID.get(req.arg("said"), "")
    shown = req.arg("v")
    if req.arg("said") == "version" and VERSION_RE.fullmatch(shown):
        said = "Claude Code answers with version %s%s." % (
            shown, " (as pinned)" if shown == app.claude.version else
            ", but %s is pinned" % app.claude.version)
    models = list(MODELS)
    chosen = app.db.setting("default_model")
    if chosen not in [value for value, _ in models]:
        models.append((chosen, chosen))
    body = render(
        _PAGE, verified="1" if app.claude.verified() else "0",
        claude=fetch_words(app.claude, "Claude Code", 230),
        version=app.claude.version or "(none)",
        login=login_words(app.layout.logged_in()),
        pdf=fetch_words(app.pdf, "The PDF helper", 25),
        models=pages.options(models, chosen),
        efforts=pages.options(EFFORTS, app.db.setting("default_effort")),
        jobs=pages.options((("1", "One"), ("2", "Two")),
                           app.db.setting("jobs_at_a_time")),
        max=sessmod.MAX_SESSIONS, terminals=terminal_list(app))
    html = pages.layout("Settings · The AI room", join([body]), current="settings",
                        said=said, scripts=("settings/settings.js",))
    return page_response(html)


def save(app, values):
    changed = app.db.set_settings(values)
    if "jobs_at_a_time" in changed:
        app.queue.wake()
    return changed


def settings_post(app, req):
    form = req.form()
    values = {name: form[name][0] for name in dbmod.SETTINGS if name in form}
    try:
        save(app, values)
    except ValueError:
        return redirect(pages.url("/ai/settings", said="bad_setting"))
    return redirect(pages.url("/ai/settings", said="saved"))


def start_fetch(app, what):
    """'fetching', 'verified' or 'not_pinned'; HttpError for another word."""
    install = {"claude": app.claude, "pymupdf": app.pdf}.get(what)
    if install is None:
        raise HttpError(400, "bad_fetch", "The field what must be claude or pymupdf.")
    if install.verified():
        return "verified"
    if not install.pinned():
        return "not_pinned"
    install.fetch()
    return "fetching"


def fetch_post(app, req):
    return redirect(pages.url("/ai/settings", said=start_fetch(app, req.field("what"))))


def version_post(app, req):
    if not app.claude.verified():
        return redirect(pages.url("/ai/settings", said="no_claude"))
    found = cli.version(app.layout)
    if not found:
        return redirect(pages.url("/ai/settings", said="version_bad"))
    return redirect(pages.url("/ai/settings", said="version", v=found))


def api_status(app, req):
    return json_response(app.status())


def api_fetch(app, req):
    body = req.json("bad_fetch") if req.body else {}
    answer = start_fetch(app, body.get("what", "claude"))
    if answer == "not_pinned":
        raise HttpError(409, "not_pinned", SAID["not_pinned"])
    install = app.claude if body.get("what", "claude") == "claude" else app.pdf
    return json_response({"ok": True, "state": answer,
                          "fetch": install.fetch_state()}, 202)


def api_version(app, req):
    if not app.claude.verified():
        raise HttpError(409, "no_claude", cli.NO_CLAUDE)
    found = cli.version(app.layout)
    return json_response({"ok": found is not None, "version": found,
                          "expected": app.claude.version,
                          "matches": found == app.claude.version})


def api_settings(app, req):
    body = req.json("bad_setting")
    for name in body:
        if name not in dbmod.SETTINGS:
            raise HttpError(400, "bad_setting", "The setting %s is not known." % str(name)[:40])
    try:
        changed = save(app, body)
    except ValueError as error:
        raise HttpError(400, "bad_setting", "The setting %s has no such choice."
                        % error.args[0])
    return json_response({"ok": True, "changed": changed})


def routes(app):
    def bind(function):
        return lambda req: function(app, req)

    return [
        Route("GET", r"/ai/settings", bind(settings_page), "cookie", "page"),
        Route("POST", r"/ai/settings", bind(settings_post), "cookie", "page"),
        Route("POST", r"/ai/settings/fetch", bind(fetch_post), "cookie", "page"),
        Route("POST", r"/ai/settings/version", bind(version_post), "cookie", "page"),
        Route("GET", r"/ai/api/status", bind(api_status), "key-or-cookie", "json"),
        Route("POST", r"/ai/api/fetch", bind(api_fetch), "key-or-cookie", "json"),
        Route("GET", r"/ai/api/claude/version", bind(api_version), "key-or-cookie",
              "json"),
        Route("POST", r"/ai/api/settings", bind(api_settings), "key-or-cookie", "json"),
    ]
