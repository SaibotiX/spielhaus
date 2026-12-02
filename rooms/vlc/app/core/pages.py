# rooms/vlc/app/core/pages.py — the VLC room's three pages: the login, a
# one-sentence error page, and the player's shell (an empty element that the
# script fills with the library and the player).
#
# Templates are Python strings with {name} placeholders; render() escapes
# every value. No inline style, no inline script, no event handler: the
# script and the style sheet are files under /vlc/www/. Every class name
# starts with `vl-`.

import html

_PLAIN = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VLC</title>
<link rel="stylesheet" href="/vlc/www/vlc.css">
</head>
<body class="vl-plain">
<main class="vl-sheet">
<h1 class="vl-title">The VLC room</h1>
{body}</main>
</body>
</html>
"""

_LOGIN = """<form class="vl-form" method="post" action="/vlc/login">
<label for="vlPassword">Password</label>
<input id="vlPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="vl-button vl-main">Log in</button>
</form>
"""

_SENTENCE = '<p class="vl-error" role="alert">{sentence}</p>\n'
_BACK = '<p><a class="vl-link" href="/vlc/">Back to the room</a></p>\n'

_PLAYER = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#16181c">
<title>VLC</title>
<link rel="stylesheet" href="/vlc/www/vlc.css">
</head>
<body class="vl-room">
<div id="vlRoom" class="vl-root"></div>
<noscript><p class="vl-error">The VLC room needs JavaScript.</p></noscript>
<script type="module" src="/vlc/www/main.js"></script>
</body>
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


def player_page():
    return _PLAYER
