# rooms/butler/app/core/fence.py — the fence around a room's own words.
#
# An errand passes on named fields only, but a text among them can still
# carry what must stay in the butler: a download or indexer address (it
# can hold a key), a magnet link, a key written as name=value, a torrent's
# hash, a download client's job id, the folder a download lies in. named()
# takes these out of a name (a job, a torrent, a release); said() also cuts
# folders out of a message a room wrote (why a download is stuck, why a
# request was refused). core/client.py puts every room's own error text
# through said(); the room modules do the same with what they read
# (rooms/clientparts.py adds the stricter plain() for the rooms that know
# the Usenet provider's host and the VPN exit).

import html
import re

from core import shape

ADDRESS = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://\S*")
MAGNET = re.compile(r"magnet:\S*", re.IGNORECASE)
# an address written with %-codes ("https%3A%2F%2F..."), as one word
CODED = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*%3[Aa](?:%2[Ff]){2}\S*")
# A key written as name=value. The name ends in one of these words,
# whatever stands before them in it ("x_api_key", "access_token", a
# site's session or clearance cookie): a word boundary alone would miss
# those.
# The "=" may be written as its %-code ("apikey%3D...").
PAIR = re.compile(r"(?<![\w.-])[\w.-]*?(?:api_?key|passkey|password|passwd|pwd|pass"
                  r"|token|auth|key|sid|sessid|session(?:_?id)?|secret|clearance"
                  r"|cookie|signature|sig|username|user|login)(?:=|%3[Dd])\S+",
                  re.IGNORECASE)
# What follows the word "cookie" as name=value, whatever the names are
# ("Cookie a=1; b=2"): the word stays, the pairs go.
_ONE = r"[^\s=;,]+=[^\s;,]*"
COOKIE = re.compile(r"\b((?:set-)?cookies?:?\s+)%s(?:[;,]\s*%s)*" % (_ONE, _ONE),
                    re.IGNORECASE)
# a job id of the Usenet client
JOB = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}"
                 r"-[0-9a-f]{12}(?![0-9a-f])")   # also beside a letter or an underscore
HASH = re.compile(r"\b(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[A-Z2-7]{32})\b")
FOLDERS = re.compile(r"(?<![\w.:/])/(?:[^\s/\"']+/)+")
# a magnet link first: it holds addresses of its own, and is one word
# (COOKIE's word keeps what its first group took: the word "cookie")
IN_A_NAME = ((MAGNET, "(an address)"), (ADDRESS, "(an address)"), (CODED, "(an address)"),
             (COOKIE, r"\1(a key)"), (PAIR, "(a key)"), (JOB, "(a job)"),
             (HASH, "(a hash)"))
CUT = 2000                              # characters of a text that are looked at


def without(patterns, value, cap):
    """`value` as one line with every match of `patterns` replaced by its
    word; None for nothing. Only the first CUT characters are looked at.
    The word the cut went through is known in part only, and no pattern
    fits a part: half an address is still most of it. So when that word
    would show (the text before it shrank to less than `cap`), it goes."""
    text = shape.clean(value, 10 ** 7)
    if not text:
        return None
    cut, text = len(text) > CUT, text[:CUT]
    for pattern, word in patterns:
        text = pattern.sub(word, text)
    if cut and len(text) <= cap:
        text = text.rpartition(" ")[0] + " …"
    return shape.clean(text, cap)


def named(value, cap=200):
    """A name a room gives (a job, a torrent, a release) as one line with
    no address, key, hash or job id in it; None for nothing. A torrent
    without its data yet is named by its hash, and a job the client still
    fetches by the address it fetches from: neither may go out. Some
    indexers leave HTML entities in a release's name (&amp;, &eacute;):
    they are written as the letters they stand for, and that is done
    before anything is taken out, so an entity hides no address."""
    return without(IN_A_NAME, html.unescape(value)
                   if isinstance(value, str) else value, cap)


def said(value, cap=240):
    """A message a room wrote (why a download is stuck, why one failed, why
    a request was refused): as named(), and with no folder in it either. A
    file keeps its name; the way to it is cut. None for nothing."""
    text = named(value, 2000)
    return shape.clean(FOLDERS.sub("", text), cap) if text else None
