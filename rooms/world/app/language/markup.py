# rooms/world/app/language/markup.py — the HTML of a dictionary entry as
# text: tags removed, entities decoded, spaces collapsed, and the searches the
# entry parser (entries.py) cuts an entry apart with. Carries over the section
# "HTML" of yomu/lexicon.lua of the Yomu plugin, and the Lua
# patterns that its section "Entries" reads an entry with.
#
# The Lua's patterns are carried over as plain searches from left to right
# (a pattern that is tried again from every position costs the square of an
# entry's length when the entry is hostile): an entry is read in time
# proportional to its length, whatever it holds. White space is ASCII's
# alone, as in the Lua. A numbered entity that names no character becomes
# U+FFFD (the Lua writes bytes that are no text, or stops with an error).

import re

# What Lua's %s matches.
SPACE = " \t\n\v\f\r"
_SPACES = re.compile("[ \t\n\v\f\r]+")
_HEX_ENTITY = re.compile("&#x([0-9A-Fa-f]+);")
_DEC_ENTITY = re.compile("&#([0-9]+);")
_NAMED_ENTITY = re.compile("&([A-Za-z]+);")
_ENTITIES = {"lt": "<", "gt": ">", "quot": '"', "apos": "'", "nbsp": " ", "amp": "&"}
_ASCII_LOWER = {code: code + 32 for code in range(65, 91)}
_NO_CHARACTER = chr(0xFFFD)


def ascii_lower(s):
    """The string with A to Z in lower case and nothing else changed (what
    Lua's string.lower does to UTF-8 text)."""
    return s.translate(_ASCII_LOWER)


def trim(s):
    return s.strip(SPACE)


def _character(digits, base):
    digits = digits.lstrip("0") or "0"
    # no code point has more digits (and int() refuses numbers of any length)
    if len(digits) > 7:
        return _NO_CHARACTER
    code = int(digits, base)
    if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
        return _NO_CHARACTER
    return chr(code)


def unescape(s):
    s = _HEX_ENTITY.sub(lambda found: _character(found.group(1), 16), s)
    s = _DEC_ENTITY.sub(lambda found: _character(found.group(1), 10), s)
    return _NAMED_ENTITY.sub(lambda found: _ENTITIES.get(found.group(1), found.group(0)), s)


def strip_tags(s):
    """s without its tags: Lua's gsub("<[^>]*>", "")."""
    out, at = [], 0
    while True:
        start = s.find("<", at)
        end = s.find(">", start + 1) if start >= 0 else -1
        if end < 0:
            break
        out.append(s[at:start])
        at = end + 1
    out.append(s[at:])
    return "".join(out)


def between(s, opener, closer):
    """What stands between each opener and the next closer: Lua's
    gmatch(opener .. "(.-)" .. closer). Without a closer nothing further matches."""
    at = 0
    while True:
        start = s.find(opener, at)
        end = s.find(closer, start + len(opener)) if start >= 0 else -1
        if end < 0:
            return
        yield s[start + len(opener):end]
        at = end + len(closer)


def without(s, opener, closer):
    """s without each opener … closer: Lua's gsub(opener .. ".-" .. closer, "")."""
    out, at = [], 0
    while True:
        start = s.find(opener, at)
        end = s.find(closer, start + len(opener)) if start >= 0 else -1
        if end < 0:
            break
        out.append(s[at:start])
        at = end + len(closer)
    out.append(s[at:])
    return "".join(out)


def skip_space(s, at):
    while at < len(s) and s[at] in SPACE:
        at += 1
    return at


def br_split(s):
    """The pieces of s between its <br>, <br/> and <br /> tags, the last
    piece too: what Lua's gmatch("(.-)<br%s*/?>") finds in s .. "<br>"."""
    at = search = 0
    while True:
        tag = s.find("<br", search)
        if tag < 0:
            yield s[at:]
            return
        end = skip_space(s, tag + 3)
        if s.startswith("/", end):
            end += 1
        if s.startswith(">", end):
            yield s[at:tag]
            at = search = end + 1
        else:
            search = tag + 3


def _divs(html):
    """The content of each <div …> … </div>: Lua's gmatch("<div[^>]*>(.-)</div>")."""
    at = 0
    while True:
        start = html.find("<div", at)
        opened = html.find(">", start + 4) if start >= 0 else -1
        end = html.find("</div>", opened + 1) if opened >= 0 else -1
        if end < 0:
            return
        yield html[opened + 1:end]
        at = end + 6


def clean_text(s):
    """Text of an HTML fragment: tags removed, entities decoded, spaces collapsed."""
    if "<" in s:
        s = strip_tags(s)
    if "&" in s:
        s = unescape(s)
    if _SPACES.search(s):
        s = trim(_SPACES.sub(" ", s))
    return s


def div_texts(html):
    """The text blocks (<div>s, or lines) of an entry of a plain dictionary."""
    found = [s for s in map(clean_text, _divs(html)) if s != ""]
    if not found:
        for piece in br_split(html):
            for line in piece.split("\n"):
                s = clean_text(line)
                if s != "":
                    found.append(s)
    return found
