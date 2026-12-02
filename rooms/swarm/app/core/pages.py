# rooms/swarm/app/core/pages.py — the Swarm room's three pages: the login, a
# one-sentence error page, and the room's shell (an empty element that the
# script fills).
#
# Templates are Python strings with {name} placeholders; render() escapes
# every value. No inline style, no inline script, no event handler: the
# script and the style sheet are files under /swarm/www/. Every class name
# starts with `sw-`.

import html

_PLAIN = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Swarm</title>
<link rel="stylesheet" href="/swarm/www/swarm.css">
</head>
<body class="sw-plain">
<main class="sw-sheet">
<h1 class="sw-title">The Swarm room</h1>
{body}</main>
</body>
</html>
"""

_LOGIN = """<form class="sw-form" method="post" action="/swarm/login">
<label for="swPassword">Password</label>
<input id="swPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="sw-button sw-main">Log in</button>
</form>
"""

_SENTENCE = '<p class="sw-error" role="alert">{sentence}</p>\n'
_BACK = '<p><a class="sw-link" href="/swarm/">Back to the room</a></p>\n'

_ROOM = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#14171c">
<title>Swarm</title>
<link rel="stylesheet" href="/swarm/www/swarm.css">
</head>
<body class="sw-room">
<div id="swRoom" class="sw-root"></div>
<noscript><p class="sw-error">The Swarm room needs JavaScript.</p></noscript>
<script type="module" src="/swarm/www/main.js"></script>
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


def room_page():
    return _ROOM
