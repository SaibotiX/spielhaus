# rooms/ai/app/link/butlercli.py — the `butler` command: Claude Code's way to
# the butler (rooms/butler), the house's room that runs errands in the other
# rooms and holds their keys, so the AI room never does (run by the wrapper
# bin/butler as `python3 -I /app/link/butlercli.py`). Standard library only.
#
#   butler help [ROOM or OP]     the butler's own help text
#   butler rooms                 the rooms it can reach and what each does
#   butler <op> [ARGS]
#     ARGS: a JSON object as one argument, @file.json, or - (stdin); {} when
#     left out; at most 1 MB (the butler's own cap)
#
# One HTTP/1.0 request per call over the unix socket $BUTLER_SOCKET (else
# /butler/butler.sock, the butler's door, mounted read-only into the room):
# POST /call {"op", "args", "session"}. There is no key: whoever can open
# the socket is the AI room, and the butler offers errands and nothing else.
# "session" says which terminal asks (AI_TERMINAL, a mark the room gives
# each terminal it starts) and which conversation of Claude Code
# (CLAUDE_CODE_SESSION_ID); the butler ties the user's code to them, so
# that it holds for one session and ends with it (`butler help key`).
# Neither is a secret, and neither is printed. The butler
# answers {"ok": true, "result": ...} (printed as JSON; the help's text raw;
# exit 0) or {"ok": false, "error", "sentence"} (the sentence on stderr, exit
# 1). An errand may wait up to nine minutes, so the command waits eleven. A
# mistake on the command line, a butler that cannot be reached, or a PDF
# terminal of the hub (HUB_SESSION pdf-<digits>: that terminal works on one
# PDF only, and the command refuses before it connects): one sentence on
# stderr, exit 2. A timeout, a broken connection or an answer that is not
# the expected JSON: one sentence, exit 1. Control characters of the
# butler's text are dropped before they reach the terminal.

import http.client
import json
import os
import re
import socket
import sys

USAGE = ("usage: butler help [ROOM or OP] | butler rooms | butler <op> [ARGS] "
         "(ARGS: a JSON object, @file.json or -)")
NO_BUTLER = ("The butler cannot be reached right now. It is the house's room "
             "`butler`; on the server `bin/spielhaus up butler` starts it.")
PDF_ONLY = "This terminal works on one PDF only; the butler is not open to it."
# The butler went away under a call: it was restarted (new code was put
# in), or it stopped. A bare sentence would say neither why nor what to
# do, and such a call could be run again blind.
BROKE_OFF = ("The connection to the butler broke off before it answered: the "
             "butler stopped or was restarted while it worked on this call. "
             "What it had asked a room for by then may have happened all the "
             "same, so look before running it again (the room's status or "
             "list errand, `butler pending`). `butler rooms` says whether "
             "the butler is back; handles it gave out before are stale then, "
             "and the list they came from gives new ones.")
# What a refusal on the command line says: what is wrong, and where to read
# on (the errand's own help). It names no argument of its own choosing: an
# example key that the errand does not take would send the reader to a
# second refusal.
BAD_ARGS = ("What follows `%(op)s` is not one JSON object. An errand's "
            "arguments are one object in single quotes, with every name in "
            "double quotes: `butler %(op)s '{\"name\": value}'`. `butler help "
            "%(op)s` shows the names it takes, with an example.")
BAD_HELP = ("`butler help` takes the name of a room or of an errand and "
            "nothing else: `butler help movies`, `butler help movies.add`; "
            "`butler help` alone lists them all.")
TOO_MANY = ("Too many arguments after `%(op)s`: an errand takes one JSON "
            "object in single quotes and nothing else on the line. `butler "
            "help %(op)s` shows it. %(usage)s")
# `butler scratchpad ...` names the scratchpad command as if it were an
# errand: say that it is a command of its own instead of "Too many arguments"
OWN_COMMAND = ("`scratchpad` is a command of its own, not an errand of the "
               "butler: run it without `butler` in front (`scratchpad list "
               "short`, `scratchpad add ...`; `scratchpad help` shows how).")
DEFAULT_SOCKET = "/butler/butler.sock"
OP_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
PDF_SESSION_RE = re.compile(r"pdf-[0-9]{1,12}")
MARK_RE = re.compile(r"[A-Za-z0-9._:-]{1,80}")
MARKS = (("AI_TERMINAL", "terminal"), ("CLAUDE_CODE_SESSION_ID", "talk"))
TIMEOUT = 660
ARGS_MAX = 1024 * 1024
ANSWER_MAX = 8 * 1024 * 1024
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class Stop(Exception):
    """One sentence for stderr and the exit code."""

    def __init__(self, sentence, code=2):
        super().__init__(sentence)
        self.sentence = sentence
        self.code = code


def clean(text):
    """The butler's text without control characters (newlines and tabs stay)."""
    return _CONTROL.sub("", str(text))


def read_args(text, stdin, op=""):
    """The ARGS argument as a dict; `op` is the errand it was written for
    (its help is named when ARGS is no JSON object)."""
    bad = BAD_HELP if op in ("", "help") else BAD_ARGS % {"op": op}
    if text == "-":
        raw = stdin.read(ARGS_MAX + 1)
    elif text.startswith("@"):
        try:
            with open(text[1:], "r", encoding="utf-8") as handle:
                raw = handle.read(ARGS_MAX + 1)
        except (OSError, UnicodeDecodeError):
            raise Stop("The ARGS file %s cannot be read." % text[1:])
    else:
        raw = text
    if len(raw) > ARGS_MAX:
        raise Stop("ARGS is larger than 1 MB.")
    try:
        value = json.loads(raw)
    except ValueError:
        raise Stop(bad)
    if not isinstance(value, dict):
        raise Stop(bad)
    return value


def parse(argv, stdin):
    """(op, args) from the command line; Stop on a mistake."""
    positional = list(argv)
    op = positional[0] if positional else "help"
    if op in ("-h", "--help"):
        op = "help"
    if not OP_RE.fullmatch(op):
        raise Stop("That is not an errand of the butler. %s" % USAGE)
    if op == "scratchpad":
        raise Stop(OWN_COMMAND)
    if len(positional) > 2:
        raise Stop(BAD_HELP if op == "help" else
                   TOO_MANY % {"op": op, "usage": USAGE})
    args = {}
    if len(positional) == 2:
        extra = positional[1]
        if op == "help" and not extra.startswith(("{", "@")) and extra != "-":
            args = {"op": extra}
        else:
            args = read_args(extra, stdin, op)
    return op, args


def socket_path(env):
    """The butler's socket; Stop (exit 2) in a PDF terminal of the hub."""
    if PDF_SESSION_RE.fullmatch(env.get("HUB_SESSION", "") or ""):
        raise Stop(PDF_ONLY)
    return env.get("BUTLER_SOCKET", "") or DEFAULT_SOCKET


def session_of(env):
    """What the butler is told about who asks: {"terminal", "talk"}, each
    only when the environment holds it in a plain form; None in a shell
    the room did not start as a terminal (no AI_TERMINAL)."""
    found = {}
    for name, key in MARKS:
        value = env.get(name, "") or ""
        if MARK_RE.fullmatch(value):
            found[key] = value
    return found if "terminal" in found else None


def send(path, body, timeout=None):
    """The open response of one POST /call; the socket closes with it.
    `timeout` in seconds, else the command's own long wait (TIMEOUT)."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(TIMEOUT if timeout is None else timeout)
    try:
        sock.connect(path)
    except OSError:
        sock.close()
        raise Stop(NO_BUTLER)
    try:
        head = ("POST /call HTTP/1.0\r\nHost: butler\r\n"
                "Content-Type: application/json\r\nContent-Length: %d\r\n\r\n"
                % len(body))
        sock.sendall(head.encode("ascii") + body)
        resp = http.client.HTTPResponse(sock, method="POST")
        resp.begin()
    except TimeoutError:
        sock.close()
        raise Stop("The butler did not answer in time.", 1)
    except (OSError, http.client.HTTPException):
        sock.close()
        raise Stop(BROKE_OFF, 1)
    resp.sock_to_close = sock
    return resp


def finish(resp):
    try:
        resp.close()
    finally:
        resp.sock_to_close.close()


def show(resp, op, stdout):
    """Print an answer of the butler; the exit code."""
    try:
        data = resp.read(ANSWER_MAX + 1)
    except TimeoutError:
        raise Stop("The butler did not answer in time.", 1)
    except (OSError, http.client.HTTPException):
        raise Stop(BROKE_OFF, 1)
    if len(data) > ANSWER_MAX:
        raise Stop("The butler's answer is larger than 8 MB.", 1)
    try:
        answer = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        answer = None
    if not isinstance(answer, dict) or answer.get("ok") not in (True, False):
        raise Stop("The butler answered something unexpected (HTTP %d)."
                   % resp.status, 1)
    if answer["ok"] is True:
        result = answer.get("result")
        if op == "help" and isinstance(result, dict) and isinstance(result.get("text"), str):
            text = clean(result["text"])
        else:
            # json.dumps escapes the controls below 0x20 itself; clean()
            # drops DEL and the C1 range, which ensure_ascii=False keeps raw
            text = clean(json.dumps(result, indent=2, ensure_ascii=False))
        stdout.write(text if text.endswith("\n") else text + "\n")
        return 0
    sentence = answer.get("sentence") or answer.get("error") or (
        "The butler refused (HTTP %d)." % resp.status)
    raise Stop(clean(sentence), 1)


def call(path, op, args, stdout, session=None):
    asked = {"op": op, "args": args}
    if session:
        asked["session"] = session
    body = json.dumps(asked).encode("ascii")
    if len(body) > ARGS_MAX:
        raise Stop("ARGS is larger than 1 MB.")
    resp = send(path, body)
    try:
        return show(resp, op, stdout)
    finally:
        finish(resp)


def main(argv=None, env=None, stdin=None, stdout=None, stderr=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        path = socket_path(env)
        op, args = parse(argv, stdin)
        return call(path, op, args, stdout, session_of(env))
    except Stop as stop:
        stderr.write(stop.sentence + "\n")
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
