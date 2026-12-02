# rooms/vlc/app/subtitles/texts.py — the words of subtitles, as the page
# shows them itself: read from a subtitle file (SubRip .srt, WebVTT .vtt,
# SubStation .ass and .ssa) or from the blocks of a subtitle track that lies
# inside a film.
#
# What comes out is always the same: cues, each [the second it appears, the
# second it goes, its text, whether it stands at the top of the picture].
# The text is plain: the page shows it as text and never as markup, so the
# markings subtitles carry (slanted, coloured, moved about) are taken out
# here, and a cue that is no text at all (a drawing, as SubStation files use
# for signs) is left out.
#
# Subtitle files came from the internet like everything in the library: a
# file is read up to FILE_MOST bytes, at most CUES_MOST cues are kept, and a
# cue's text is cut at TEXT_MOST characters.

import re

FILE_MOST = 4 * 1024 * 1024
CUES_MOST = 20000
TEXT_MOST = 600
LINES_MOST = 6
LASTS = 4.0                  # seconds a cue without an end is shown

_SRT_TIME = re.compile(r"(\d{1,3}):(\d{1,2}):(\d{1,2})[,.](\d{1,3})\s*-->\s*"
                       r"(\d{1,3}):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
_VTT_TIME = re.compile(r"(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})\.(\d{1,3})\s*-->\s*"
                       r"(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})\.(\d{1,3})")
_ASS_TIME = re.compile(r"(\d{1,2}):(\d{1,2}):(\d{1,2})[.:](\d{1,2})")
_TAG = re.compile(r"<[^<>]{0,120}>")
_OVERRIDE = re.compile(r"\{[^{}]{0,400}\}")
_TOP = re.compile(r"\\an[789](?![0-9])|\\a[567](?![0-9])")
_DRAWING = re.compile(r"\\p[1-9]")


def decode(data):
    """A subtitle file's bytes as text: UTF-8 when it is that, UTF-16 when
    it says so at its front, else the old Western encoding."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def plain(text):
    """(a cue's text without its markings, whether it stands at the top),
    or None when it is no text at all."""
    top = bool(_TOP.search(text))
    if _DRAWING.search(text):
        return None
    text = _OVERRIDE.sub("", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    text = _TAG.sub("", text)
    lines = []
    for line in text.replace("\r", "\n").split("\n"):
        line = "".join(char if char.isprintable() else " " for char in line)
        line = " ".join(line.split())
        if line:
            lines.append(line)
    text = "\n".join(lines[:LINES_MOST])[:TEXT_MOST]
    return (text, top) if text else None


def _cue(start, end, text):
    found = plain(text)
    if found is None or end <= start or start < 0:
        return None
    return [round(start, 3), round(end, 3), found[0], found[1]]


def _clock(hours, minutes, seconds, fraction, digits):
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(fraction) / (10 ** digits)


def from_srt(text):
    """The cues of a SubRip file; a WebVTT file reads the same but for its
    times."""
    return _blocks(text, _SRT_TIME)


def from_vtt(text):
    return _blocks(text, _VTT_TIME)


def _blocks(text, pattern):
    cues = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    at = 0
    while at < len(lines) and len(cues) < CUES_MOST:
        found = pattern.search(lines[at])
        at += 1
        if found is None:
            continue
        g = found.groups()
        start = _clock(g[0], g[1], g[2], g[3], len(g[3]))
        end = _clock(g[4], g[5], g[6], g[7], len(g[7]))
        words = []
        while at < len(lines) and lines[at].strip() and pattern.search(lines[at]) is None:
            words.append(lines[at])
            at += 1
        cue = _cue(start, end, "\n".join(words))
        if cue is not None:
            cues.append(cue)
    return cues


def from_ass(text):
    """The cues of a SubStation file: its Dialogue lines, read by the
    Format line that stands before them."""
    cues = []
    fields = None
    events = False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        low = line.lower()
        if low.startswith("["):
            events, fields = low.startswith("[events"), None
            continue
        if not events:
            continue
        if low.startswith("format:"):
            fields = [name.strip().lower() for name in line.split(":", 1)[1].split(",")]
            continue
        if not low.startswith("dialogue:") or not fields or "text" not in fields:
            continue
        values = line.split(":", 1)[1].split(",", len(fields) - 1)
        if len(values) != len(fields):
            continue
        row = dict(zip(fields, values))
        start, end = _ass_clock(row.get("start", "")), _ass_clock(row.get("end", ""))
        if start is None or end is None:
            continue
        cue = _cue(start, end, row["text"])
        if cue is not None:
            cues.append(cue)
            if len(cues) >= CUES_MOST:
                break
    return cues


def _ass_clock(text):
    found = _ASS_TIME.search(text)
    if found is None:
        return None
    hours, minutes, seconds, hundredths = found.groups()
    return _clock(hours, minutes, seconds, hundredths, len(hundredths))


def from_file(data, ending):
    """The cues of a subtitle file with this ending (".srt", ".vtt", ".ass",
    ".ssa"), in the order of their appearing."""
    text = decode(data[:FILE_MOST])
    if ending in (".ass", ".ssa"):
        cues = from_ass(text)
    elif ending == ".vtt":
        cues = from_vtt(text)
    else:
        cues = from_srt(text)
    cues.sort(key=lambda cue: cue[0])
    return cues


def from_block(form, start, lasts, data):
    """The cue in one block of a film's subtitle track. form: "srt" (the
    block is the text), "vtt" (the same) or "ass" (the block is a Dialogue
    line without its times: eight fields, then the text)."""
    if data is None:
        return None
    text = data[:8 * TEXT_MOST].decode("utf-8", "replace")
    if form == "ass":
        fields = text.split(",", 8)
        if len(fields) < 9:
            return None
        text = fields[8]
    return _cue(start, start + (lasts if lasts and lasts > 0 else LASTS), text)
