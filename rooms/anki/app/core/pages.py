# rooms/anki/app/core/pages.py — the Anki room's pages as the server sends
# them: the login, a one-sentence error page, the shell that every screen of
# the room starts from (the bar on top and an empty middle that the script
# fills), the engine's last lines, and the card frame.
#
# Templates are Python strings with {name} placeholders; render() escapes
# every value. No inline style, no inline script, no event handler: the
# script and the style sheet are files under /anki/www/. Every class name
# starts with `ak-`. The one page with a script inside it is the card
# frame, which is shut off from the room and can load no file (see FRAME).

import html

_PLAIN = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Anki</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="/anki/www/anki.css">
</head>
<body class="ak-plain">
<main class="ak-sheet">
<h1 class="ak-title">The Anki room</h1>
{body}</main>
</body>
</html>
"""

_LOGIN = """<form class="ak-form" method="post" action="/anki/login">
<label for="akPassword">Password</label>
<input id="akPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="ak-button ak-primary">Log in</button>
</form>
"""

_SENTENCE = '<p class="ak-error" role="alert">{sentence}</p>\n'
_BACK = '<p><a class="ak-link" href="/anki/">Back to the decks</a></p>\n'
_LOG = ('<p><a class="ak-link" href="/anki/">Back to the decks</a></p>\n'
        '<p class="ak-muted">What Anki&#x27;s engine wrote when something went wrong, the newest '
        'lines last. A line can quote a card, so it is shown here and nowhere else.</p>\n'
        '<pre class="ak-log">{text}</pre>\n')

# The shell. `view` names the screen the script draws into the middle, `arg`
# what it is about (a deck, a note, one of Anki's own pages).
_APP = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Anki</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="/anki/www/anki.css">
</head>
<body class="ak-app" data-view="{view}" data-arg="{arg}">
<header class="ak-bar">
<nav class="ak-nav" aria-label="The room's screens">
<a class="ak-tab" data-tab="decks" href="/anki/">Decks</a>
<a class="ak-tab" data-tab="note" href="/anki/add">Add</a>
<a class="ak-tab" data-tab="browse" href="/anki/browse">Browse</a>
<a class="ak-tab" data-tab="stats" href="/anki/stats">Statistics</a>
<a class="ak-tab" data-tab="sync" href="/anki/sync">Sync</a>
<a class="ak-tab" data-tab="files" href="/anki/files">Files</a>
</nav>
<form class="ak-out" method="post" action="/anki/logout">
<button type="submit" class="ak-quiet">Log out</button>
</form>
</header>
<main id="akMain" class="ak-main"></main>
<div id="akLayer" class="ak-layer"></div>
<noscript><p class="ak-error">The room needs JavaScript.</p></noscript>
<script type="module" src="/anki/www/app.js"></script>
</body>
</html>
"""

# The card frame: the one place where a card's own HTML and scripts are
# shown. Its headers (app/core/cardframe.py) shut it off from the room and
# from the internet, so it can load no file: the script below is all it
# starts with, and everything else (Anki's own reviewer script, the card,
# its pictures and sounds) is handed in by the page around it as messages.
FRAME = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>card</title>
<script>
%s
</script>
</head>
<body class="card"><div id="_mark" hidden>&#x2731;</div><div id="_flag" hidden>&#x25A0;</div><div id="qa" dir="auto"></div></body>
</html>
"""


def render(template, **values):
    """Fill `template`; every value is escaped."""
    return template.format(**{name: html.escape(str(value), quote=True)
                              for name, value in values.items()})


def login_page(sentence=""):
    body = (render(_SENTENCE, sentence=sentence) if sentence else "") + _LOGIN
    return _PLAIN.replace("{body}", body)


def error_page(sentence):
    return _PLAIN.replace("{body}", render(_SENTENCE, sentence=sentence) + _BACK)


def log_page(lines):
    text = "\n".join(lines) if lines else "(nothing was written)"
    return _PLAIN.replace("{body}", render(_LOG, text=text))


def app_page(view, arg=""):
    return render(_APP, view=view, arg=arg)
