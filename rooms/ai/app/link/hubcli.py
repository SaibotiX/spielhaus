# rooms/ai/app/link/hubcli.py — the `hub` command: Claude Code's way to the
# hub's features in a session the hub started (run by the wrapper bin/hub
# as `python3 -I /app/link/hubcli.py`). Standard library only.
#
#   hub help [op]                        the hub's own help text
#   hub <op> [ARGS] [--file PATH] [--out PATH]
#     ARGS: a JSON object as one argument, @file.json, or - (stdin); {} when
#     left out
#
# One HTTP/1.0 request per call over the unix socket $HUB_SOCKET, with
# "Authorization: Bearer $HUB_TOKEN" (the hub's key for this session; it is
# never printed or put in a URL):
#   no --file/--out  POST /agent/call {"op", "args"}
#   --file PATH      POST /agent/upload?op=&args= with the file as the body
#   --out PATH       GET /agent/file?op=&args=, the body written to PATH
# The hub answers {"ok": true, "result": ...} (printed as JSON; the help's
# text raw; exit 0) or {"ok": false, "error", "sentence"} (the sentence on
# stderr, exit 1). Without a session (no token or socket), when the hub
# cannot be reached, or for a call it cannot understand: one sentence on
# stderr, exit 2. Control characters of the hub's text are dropped before
# they reach the terminal.

import http.client
import json
import os
import re
import secrets
import socket
import stat
import sys
import urllib.parse

USAGE = ("usage: hub help [op] | hub <op> [ARGS] [--file PATH] [--out PATH] "
         "(ARGS: a JSON object, @file.json or -)")
NO_SESSION = "The hub command works only in an AI terminal the hub started."
NO_HUB = "The hub cannot be reached right now; try again in a moment."
OP_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
TIMEOUT = 300
CHUNK = 64 * 1024
ARGS_MAX = 8 * 1024 * 1024
UPLOAD_MAX = 64 * 1024 * 1024
ANSWER_MAX = 32 * 1024 * 1024
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class Stop(Exception):
    """One sentence for stderr and the exit code."""

    def __init__(self, sentence, code=2):
        super().__init__(sentence)
        self.sentence = sentence
        self.code = code


def clean(text):
    """The hub's text without control characters (newlines and tabs stay)."""
    return _CONTROL.sub("", str(text))


def read_args(text, stdin):
    """The ARGS argument as a dict."""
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
        raise Stop("ARGS is larger than 8 MB.")
    try:
        value = json.loads(raw)
    except ValueError:
        raise Stop("ARGS must be a JSON object, for example '{\"q\": \"word\"}'.")
    if not isinstance(value, dict):
        raise Stop("ARGS must be a JSON object, for example '{\"q\": \"word\"}'.")
    return value


def parse(argv, stdin):
    """(op, args, file, out) from the command line; Stop on a mistake."""
    positional, file_path, out_path = [], None, None
    items = list(argv)
    while items:
        item = items.pop(0)
        for flag in ("--file", "--out"):
            if item == flag or item.startswith(flag + "="):
                if item == flag:
                    if not items:
                        raise Stop("%s needs a path. %s" % (flag, USAGE))
                    value = items.pop(0)
                else:
                    value = item[len(flag) + 1:]
                if not value:
                    raise Stop("%s needs a path. %s" % (flag, USAGE))
                if flag == "--file":
                    file_path = value
                else:
                    out_path = value
                break
        else:
            positional.append(item)
    if file_path is not None and out_path is not None:
        raise Stop("Use --file or --out, not both.")
    op = positional[0] if positional else "help"
    if op in ("-h", "--help"):
        op = "help"
    if not OP_RE.fullmatch(op):
        raise Stop("That is not an op of the hub. %s" % USAGE)
    if len(positional) > 2:
        raise Stop("Too many arguments: put them into one JSON object. %s" % USAGE)
    args = {}
    if len(positional) == 2:
        extra = positional[1]
        if op == "help" and not extra.startswith(("{", "@")) and extra != "-":
            args = {"op": extra}
        else:
            args = read_args(extra, stdin)
    return op, args, file_path, out_path


def session(env):
    """(socket path, token) from the environment; Stop (exit 2) without."""
    path, token = env.get("HUB_SOCKET", ""), env.get("HUB_TOKEN", "")
    if not path or not TOKEN_RE.fullmatch(token):
        raise Stop(NO_SESSION)
    return path, token


def send(path, token, method, target, body=(), length=0,
         content_type="application/json"):
    """The open response of one request; the socket closes with it."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(TIMEOUT)
    try:
        sock.connect(path)
    except OSError:
        sock.close()
        raise Stop(NO_HUB)
    try:
        head = ("%s %s HTTP/1.0\r\nHost: hub\r\nAuthorization: Bearer %s\r\n"
                "Content-Type: %s\r\nContent-Length: %d\r\n\r\n"
                % (method, target, token, content_type, length))
        sock.sendall(head.encode("ascii"))
        for chunk in body:
            sock.sendall(chunk)
        resp = http.client.HTTPResponse(sock, method=method)
        resp.begin()
    except Stop:
        sock.close()
        raise
    except TimeoutError:
        sock.close()
        raise Stop("The hub did not answer in time.", 1)
    except (OSError, http.client.HTTPException):
        sock.close()
        raise Stop("The connection to the hub broke off.", 1)
    resp.sock_to_close = sock
    return resp


def finish(resp):
    try:
        resp.close()
    finally:
        resp.sock_to_close.close()


def show(resp, op, stdout):
    """Print an answer of the hub; the exit code."""
    try:
        data = resp.read(ANSWER_MAX + 1)
    except (OSError, http.client.HTTPException):
        raise Stop("The connection to the hub broke off.", 1)
    try:
        answer = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        answer = None
    if not isinstance(answer, dict) or len(data) > ANSWER_MAX:
        raise Stop("The hub answered something unexpected (HTTP %d)." % resp.status, 1)
    if answer.get("ok") is True:
        result = answer.get("result")
        if op == "help" and isinstance(result, dict) and isinstance(result.get("text"), str):
            text = clean(result["text"])
            stdout.write(text if text.endswith("\n") else text + "\n")
        else:
            stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        return 0
    sentence = answer.get("sentence") or answer.get("error") or (
        "The hub refused (HTTP %d)." % resp.status)
    raise Stop(clean(sentence), 1)


def file_chunks(handle, size):
    remaining = size
    while remaining:
        block = handle.read(min(CHUNK, remaining))
        if not block:
            raise Stop("The file changed while it was sent.", 1)
        remaining -= len(block)
        yield block


def upload(path, token, op, args, file_path, stdout):
    try:
        handle = open(file_path, "rb")
    except OSError:
        raise Stop("The file %s cannot be read." % file_path)
    with handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise Stop("%s is not a regular file." % file_path)
        if info.st_size > UPLOAD_MAX:
            raise Stop("The file is larger than 64 MB.")
        query = urllib.parse.urlencode({"op": op, "args": json.dumps(args)})
        resp = send(path, token, "POST", "/agent/upload?" + query,
                    file_chunks(handle, info.st_size), info.st_size,
                    "application/octet-stream")
    try:
        return show(resp, op, stdout)
    finally:
        finish(resp)


def download(path, token, op, args, out_path, stdout):
    query = urllib.parse.urlencode({"op": op, "args": json.dumps(args)})
    resp = send(path, token, "GET", "/agent/file?" + query)
    try:
        kind = resp.getheader("Content-Type", "") or ""
        if resp.status != 200 or kind.startswith("application/json"):
            return show(resp, op, stdout)
        folder = os.path.dirname(out_path) or "."
        tmp = os.path.join(folder, ".%s.%s.part" % (os.path.basename(out_path),
                                                     secrets.token_hex(6)))
        written = 0
        try:
            handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_NOFOLLOW, 0o600)
            with os.fdopen(handle, "wb") as out:
                while True:
                    block = resp.read(CHUNK)
                    if not block:
                        break
                    out.write(block)
                    written += len(block)
            os.replace(tmp, out_path)
        except (OSError, http.client.HTTPException):
            raise Stop("The file could not be written to %s." % out_path, 1)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        name = clean(urllib.parse.unquote(resp.getheader("X-Hub-Name", "") or ""))
        stdout.write(json.dumps({"saved": out_path, "bytes": written, "name": name,
                                 "type": clean(kind)}, indent=2, ensure_ascii=False) + "\n")
        return 0
    finally:
        finish(resp)


def call(path, token, op, args, stdout):
    body = json.dumps({"op": op, "args": args}).encode("utf-8")
    resp = send(path, token, "POST", "/agent/call", [body], len(body))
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
        path, token = session(env)
        op, args, file_path, out_path = parse(argv, stdin)
        if file_path is not None:
            return upload(path, token, op, args, file_path, stdout)
        if out_path is not None:
            return download(path, token, op, args, out_path, stdout)
        return call(path, token, op, args, stdout)
    except Stop as stop:
        stderr.write(stop.sentence + "\n")
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
