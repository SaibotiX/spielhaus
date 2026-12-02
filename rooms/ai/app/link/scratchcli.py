# rooms/ai/app/link/scratchcli.py — the `scratchpad` command: Claude Code's
# way to note, in the house's one list of notes, what went wrong
# ("problem") or what the user asked for that no command can do
# ("wish"). The user sees the list on the AI room's Scratchpad tab and on
# the hub's AI page. Run by the wrapper bin/scratchpad as `python3 -I
# /app/link/scratchcli.py`; standard library only.
#
#   scratchpad help            the rules and the form (printed here, no request;
#                              no word, -h and --help too, and help ignores
#                              what follows it)
#   scratchpad add ARGS        ARGS: one JSON object {"kind", "summary",
#                              "details"} as one argument, @file.json, or -
#                              (stdin); at most 64 KB
#   scratchpad list            the notes so far, the newest first, as JSON
#   scratchpad list short      the same list without the details: id, kind,
#                              when and summary of each note. This is what
#                              Claude looks at before it writes a note (the
#                              same thing is noted once), small enough for
#                              one terminal answer when the list is long.
#                              Both lists add "count" and "full": a full
#                              list takes no more, and says so here too
#
# One HTTP/1.0 request per call over the room's own link socket
# $SCRATCHPAD_SOCKET (for a test), else <$AI_LINK or /link>/ai.sock: add is
# POST /ai/api/scratchpad {"kind", "workspace", "summary", "details"}, list
# is GET /ai/api/scratchpad. There is no key: a request on that socket counts
# as one with the key. The workspace is set here, never by ARGS: "hub" when
# HUB_SESSION is hub, "pdf" for pdf-<digits>, else "terminal". ARGS is
# checked for its shape only (the three keys, each a text) before anything
# connects; the room checks the rest and its sentence is printed as it comes.
#
# add prints {"id", "new"} (with a "note" when the same note was there
# already), list the room's {"notes", "max"}, both as JSON, exit 0. The
# room's refusal: its sentence on stderr, exit 1. A mistake on the command
# line or a room that cannot be reached: one sentence on stderr, exit 2. A
# timeout, a broken connection or an answer that is not the expected JSON:
# one sentence, exit 1. A sentence never repeats a value of ARGS. Control
# characters and the invisible marks that hide or reorder text are dropped
# from the room's text before it reaches the terminal.

import http.client
import json
import os
import re
import socket
import sys

USAGE = ("usage: scratchpad add ARGS | scratchpad list [short] | scratchpad help "
         "(ARGS: one JSON object with kind, summary and details, @file.json or -)")
SHORT = ("id", "created", "workspace", "kind", "summary")
SHORT_NOTE = "Summaries only; `scratchpad list` shows each note's details too."
# A full list must not say so only to an add, which it refuses: `list`
# would give "max" and exactly that many notes and no word of it. Both
# lists count the notes and say when no more is taken.
FULL_NOTE = ("The list is full (%d of %d notes): `scratchpad add` is refused "
             "until the user takes notes off it on the Scratchpad page. Tell "
             "the user so, and say in your answer what you would have noted.")
NO_ROOM = ("The scratchpad cannot be reached right now; the AI room's link "
           "socket is missing. Tell the user what you wanted to note.")
BAD_ARGS = ("ARGS must be one JSON object with the keys \"kind\", \"summary\" "
            "and \"details\", each a text, and no other.")
SAME = "The same note is on the list already."
KEYS = ("kind", "summary", "details")
DEFAULT_LINK = "/link"
LINK_SOCKET = "ai.sock"
PATH = "/ai/api/scratchpad"
PDF_SESSION_RE = re.compile(r"pdf-[0-9]{1,12}")
TIMEOUT = 30
ARGS_MAX = 64 * 1024
ANSWER_MAX = 4 * 1024 * 1024
# the C0 and C1 controls but tab and line feed, the zero-width and direction
# marks, the line and paragraph separators and the byte order mark
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e"
                      "\u2060-\u2069\ufeff]")

HELP = """\
scratchpad: the house's one list of notes on what went wrong and what is missing. The user
sees it on the Scratchpad page; the operator reads it to mend what went wrong and to build
what is missing.

  scratchpad add '{"kind": "problem", "summary": "...", "details": "..."}'
  scratchpad add @note.json          (or - for standard input)
  scratchpad list short              what is noted already: id, kind and summary of each note
  scratchpad list                    the notes in full, the newest first
  scratchpad help                    this text

The note is one argument in single quotes: write no apostrophe in it ("the user word",
"it is"), or the command cannot be read and nothing is noted.

kind     "problem": something went wrong that the house should do better: a wrong or
         contradicting answer, an error without a reason, a hint that led nowhere, a state
         that never changed, a step you had to work around, a guide that was unclear.
         "wish": the user asked for something that no command here can do yet.
summary  one line, 200 characters at most: what went wrong, or what is missing.
details  2000 characters at most, line breaks allowed: what you were doing, which commands
         you ran and with which keys, what they answered (states, error words, the hint),
         what you expected instead, and how it ended. For a wish: what the house would need
         (an errand, an op, a page, a button, a kind of data).

Never name what was asked for. No title, artist, author, release or file name, no folder,
calendar or entry text, no person, place or address, no search words, no id or number that
finds a title, nothing copied from a document or a web page, never a key, token or password.
Say what kind of thing it was instead: "a film from the nineties", "a season pack of 30 GB",
"a PDF of 40 pages", "a weekly entry". Command names, key names, states and error words
are what the note is for.

The list holds 100 notes at most, and only the user takes notes off it (the Scratchpad
page). Both lists say how many there are ("count") and whether more is taken ("full"). When
it is full, an add is refused: tell the user, and say in your answer what you would have
noted.

Write a note when the user asks for one, or after you offered one and the user said yes.
Not worth a note: what is normal here (a release that failed, a title nobody offers, a
full disk, a site that refuses the house's exit). Look at `scratchpad list short` first:
the same thing is noted once.
"""


class Stop(Exception):
    """One sentence for stderr and the exit code."""

    def __init__(self, sentence, code=2):
        super().__init__(sentence)
        self.sentence = sentence
        self.code = code


def clean(text):
    """The room's text without control characters and invisible marks
    (newlines and tabs stay)."""
    return _CONTROL.sub("", str(text))


def read_args(text, stdin):
    """The ARGS argument as the note's dict {kind, summary, details}."""
    if text == "-":
        raw = stdin.read(ARGS_MAX + 1)
    elif text.startswith("@"):
        try:
            with open(text[1:], "r", encoding="utf-8") as handle:
                raw = handle.read(ARGS_MAX + 1)
        except (OSError, UnicodeDecodeError):
            raise Stop("The ARGS file cannot be read.")
    else:
        raw = text
    if len(raw.encode("utf-8", "surrogatepass")) > ARGS_MAX:
        raise Stop("ARGS is larger than 64 KB.")
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        raise Stop(BAD_ARGS)
    if (not isinstance(value, dict) or sorted(value) != sorted(KEYS)
            or not all(isinstance(value[key], str) for key in KEYS)):
        raise Stop(BAD_ARGS)
    return value


def parse(argv, stdin):
    """(word, note or None) from the command line; Stop on a mistake."""
    words = list(argv)
    word = words[0] if words else "help"
    if word in ("-h", "--help"):
        word = "help"
    if word not in ("add", "list", "help"):
        raise Stop("That is not a word of the scratchpad. %s" % USAGE)
    if word == "add":
        if len(words) != 2:
            raise Stop("add takes one ARGS: put the note into one JSON object. %s"
                       % USAGE)
        return word, read_args(words[1], stdin)
    if word == "list" and words[1:] == ["short"]:
        return "short", None
    if word == "list" and len(words) > 1:
        raise Stop("list takes \"short\" or nothing more. %s" % USAGE)
    return word, None


def workspace(env):
    """Where the note is written, from HUB_SESSION; never from ARGS."""
    session = env.get("HUB_SESSION", "") or ""
    if session == "hub":
        return "hub"
    if PDF_SESSION_RE.fullmatch(session):
        return "pdf"
    return "terminal"


def socket_path(env):
    return env.get("SCRATCHPAD_SOCKET", "") or os.path.join(
        env.get("AI_LINK", "") or DEFAULT_LINK, LINK_SOCKET)


def send(path, method, body, timeout):
    """The open response of one request; the socket closes with it."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(path)
    except OSError:
        sock.close()
        raise Stop(NO_ROOM)
    try:
        head = "%s %s HTTP/1.0\r\nHost: ai\r\n" % (method, PATH)
        if body is not None:
            head += ("Content-Type: application/json\r\nContent-Length: %d\r\n"
                     % len(body))
        sock.sendall(head.encode("ascii") + b"\r\n" + (body or b""))
        resp = http.client.HTTPResponse(sock, method=method)
        resp.begin()
    except TimeoutError:
        sock.close()
        raise Stop("The AI room did not answer in time.", 1)
    except (OSError, http.client.HTTPException):
        sock.close()
        raise Stop("The connection to the AI room broke off.", 1)
    resp.sock_to_close = sock
    return resp


def finish(resp):
    try:
        resp.close()
    finally:
        resp.sock_to_close.close()


def answer_of(resp):
    """The room's answer as a dict; Stop (exit 1) for anything else, and
    for a refusal its sentence."""
    try:
        data = resp.read(ANSWER_MAX + 1)
    except TimeoutError:
        raise Stop("The AI room did not answer in time.", 1)
    except (OSError, http.client.HTTPException):
        raise Stop("The connection to the AI room broke off.", 1)
    if len(data) > ANSWER_MAX:
        raise Stop("The AI room's answer is larger than 4 MB.", 1)
    try:
        answer = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        answer = None
    unexpected = Stop("The AI room answered something unexpected (HTTP %d)."
                      % resp.status, 1)
    if not isinstance(answer, dict):
        raise unexpected
    if resp.status >= 400:
        sentence = answer.get("sentence")
        if isinstance(sentence, str) and clean(sentence).strip():
            raise Stop(clean(sentence).strip(), 1)
        raise unexpected
    return answer, unexpected


def shown(value):
    # json.dumps escapes the controls below 0x20 itself; clean() drops DEL,
    # the C1 range and the invisible marks, which ensure_ascii=False keeps
    return clean(json.dumps(value, indent=2, ensure_ascii=False)) + "\n"


def show(resp, word, stdout):
    answer, unexpected = answer_of(resp)
    if word == "add":
        number, new = answer.get("id"), answer.get("new")
        if (answer.get("ok") is not True or resp.status not in (200, 201)
                or not isinstance(number, int) or isinstance(number, bool)
                or not isinstance(new, bool)):
            raise unexpected
        result = {"id": number, "new": new}
        if not new:
            result["note"] = SAME
        stdout.write(shown(result))
        return 0
    if (resp.status != 200 or not isinstance(answer.get("notes"), list)
            or not isinstance(answer.get("max"), int)):
        raise unexpected
    count, most = len(answer["notes"]), answer["max"]
    full = 0 < most <= count and not isinstance(most, bool)
    if word == "short":
        answer = {"notes": [{key: note[key] for key in SHORT if key in note}
                            for note in answer["notes"] if isinstance(note, dict)],
                  "max": most, "note": SHORT_NOTE}
    answer = dict(answer, count=count, full=full)
    if full:
        answer["note"] = " ".join(part for part in (
            answer.get("note") if word == "short" else "", FULL_NOTE % (count, most)) if part)
    stdout.write(shown(answer))
    return 0


def call(path, word, note, env, stdout, timeout):
    body = None
    if word == "add":
        value = dict(note, workspace=workspace(env))
        # ASCII escapes: a lone surrogate of ARGS cannot break the encoding
        body = json.dumps({key: value[key] for key in
                           ("kind", "workspace", "summary", "details")}).encode("ascii")
        if len(body) > ARGS_MAX:
            raise Stop("The note is larger than 64 KB.")
    resp = send(path, "POST" if word == "add" else "GET", body, timeout)
    try:
        return show(resp, word, stdout)
    finally:
        finish(resp)


def main(argv=None, env=None, stdin=None, stdout=None, stderr=None, timeout=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        word, note = parse(argv, stdin)
        if word == "help":
            stdout.write(HELP)
            return 0
        return call(socket_path(env), word, note, env, stdout,
                    TIMEOUT if timeout is None else timeout)
    except Stop as stop:
        stderr.write(stop.sentence + "\n")
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
