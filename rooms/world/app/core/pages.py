# rooms/world/app/core/pages.py — the World room's three pages: the login, a
# one-sentence error page, and the game's shell (a canvas for the world, an
# empty layer for the game's windows, and the script that fills both).
#
# Templates are Python strings with {name} placeholders; render() escapes
# every value. No inline style, no inline script, no event handler: the
# script and the style sheet are files under /world/www/. Every class name
# starts with `wd-`.

import html

_PLAIN = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World</title>
<link rel="stylesheet" href="/world/www/world.css">
</head>
<body class="wd-plain">
<main class="wd-sheet">
<h1 class="wd-title">The World room</h1>
{body}</main>
</body>
</html>
"""

_LOGIN = """<form class="wd-form" method="post" action="/world/login">
<label for="wdPassword">Password</label>
<input id="wdPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="wd-button">Log in</button>
</form>
"""

_SENTENCE = '<p class="wd-error" role="alert">{sentence}</p>\n'
_BACK = '<p><a class="wd-link" href="/world/">Back to the world</a></p>\n'

# user-scalable=no: a double tap or a pinch on the game's buttons must not
# zoom the page away from under the player's thumbs.
_GAME = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<title>World</title>
<link rel="stylesheet" href="/world/www/world.css">
</head>
<body class="wd-game">
<canvas id="wdView" class="wd-view"></canvas>
<div id="wdUi" class="wd-ui"></div>
<noscript><p class="wd-error">The world needs JavaScript.</p></noscript>
<script type="module" src="/world/www/main.js"></script>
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


def game_page():
    return _GAME
