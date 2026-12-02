# rooms/koreader/app/core/pages.py — the KOReader room's three pages: the
# login, a one-sentence error page, and the reader (KOReader's screen with
# the room's few buttons around it).
#
# Templates are Python strings with {name} placeholders. render() escapes
# every value with html.escape unless it is a Safe string render() made, so
# a placeholder only ever receives escaped text. No inline style, no inline
# script, no event handler: the script and the stylesheet are files under
# /koreader/www/. Every class name starts with `kr-`. The pages are laid
# out for a phone first (44 px targets, 16 px fields).

import html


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


_PLAIN = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>KOReader</title>
<link rel="stylesheet" href="/koreader/www/koreader.css">
</head>
<body class="kr-body kr-plain">
<header class="kr-header">
<h1 class="kr-title">The KOReader room</h1>
</header>
<main class="kr-main">
{body}</main>
</body>
</html>
"""

_LOGIN = """<form class="kr-form" method="post" action="/koreader/login">
<label for="krPassword">Password</label>
<input id="krPassword" name="password" type="password" autocomplete="current-password" required autofocus>
<button type="submit" class="kr-button kr-primary">Log in</button>
</form>
"""


def login_page(sentence=""):
    body = render(_LOGIN)
    if sentence:
        body = render('<p class="kr-error" role="alert">{s}</p>\n{form}',
                      s=sentence, form=body)
    return render(_PLAIN, body=body)


def error_page(sentence):
    body = render('<p class="kr-error" role="alert">{s}</p>\n'
                  '<p><a class="kr-link" href="/koreader/">Back to the KOReader room</a></p>\n',
                  s=sentence)
    return render(_PLAIN, body=body)


# The reader. The stage holds KOReader's screen (a canvas the script sizes
# pixel for pixel) and one line that says what is going on while there is no
# screen. The bar holds the plugin's two buttons (page back and page forward,
# for a device without keys) and the room's menu. The text area is never
# seen: it holds the keyboard's focus, so that typed text (also from an
# input method, as for Japanese) reaches KOReader; inputmode="none" keeps the
# device's on-screen keyboard closed (KOReader shows its own).
_READER = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<title>KOReader</title>
<link rel="stylesheet" href="/koreader/www/koreader.css">
</head>
<body class="kr-body kr-reader">
<main id="krStage" class="kr-stage">
<canvas id="krScreen" class="kr-screen" width="600" height="800" hidden></canvas>
<div id="krNote" class="kr-note">
<p id="krSay" class="kr-say" role="status">Connecting…</p>
<button id="krStart" type="button" class="kr-button kr-primary" hidden>Start KOReader</button>
</div>
<textarea id="krKeys" class="kr-keys" inputmode="none" autocapitalize="off" autocomplete="off" autocorrect="off" spellcheck="false" aria-label="Keyboard input for KOReader"></textarea>
</main>
<nav id="krBar" class="kr-bar" aria-label="The room's buttons">
<button id="krBack" type="button" class="kr-key" aria-label="Page back button">◂</button>
<button id="krMenuButton" type="button" class="kr-key kr-small" aria-label="The room's menu" aria-expanded="false">⋯</button>
<button id="krForward" type="button" class="kr-key" aria-label="Page forward button">▸</button>
</nav>
<button id="krHandle" type="button" class="kr-handle" aria-label="Show the room's buttons">⋯</button>
<div id="krMenu" class="kr-menu" hidden>
<button id="krFit" type="button" class="kr-item">Use the whole window</button>
<button id="krFull" type="button" class="kr-item">Full screen</button>
<button id="krHide" type="button" class="kr-item">Hide these buttons</button>
<button id="krRestart" type="button" class="kr-item">Restart KOReader</button>
<button id="krStop" type="button" class="kr-item">Stop KOReader</button>
<a class="kr-item" href="/koreader/log" target="_blank" rel="noopener">KOReader's last lines</a>
<form method="post" action="/koreader/logout">
<button type="submit" class="kr-item">Log out</button>
</form>
<p id="krAbout" class="kr-about"></p>
</div>
<noscript><p class="kr-error">The room needs JavaScript.</p></noscript>
<script src="/koreader/www/screen.js"></script>
<script src="/koreader/www/input.js"></script>
</body>
</html>
"""


def reader_page():
    return render(_READER)


_LOG = """<p><a class="kr-link" href="/koreader/">Back to KOReader</a></p>
<p class="kr-muted">What KOReader itself wrote since its last start, the newest lines last. It can name books, so it is shown here and nowhere else.</p>
<pre class="kr-log">{text}</pre>
"""


def log_page(text):
    return render(_PLAIN, body=render(_LOG, text=text or "(nothing yet)"))
