# rooms/ai/app/runner/cli.py — one `claude -p` call, exactly as the
# framework's core/claude_cli.py makes it: no tools, no session kept, an
# empty temporary directory as the working directory (no CLAUDE.md or memory
# leaks in), the system prompt from a file, one stream-json user message on
# stdin (text, images and PDF documents as content blocks), stream-json out,
# and `--json-schema` when the job has a schema (the answer's
# structured_output comes back as `data`). The process runs in its own
# process group in the room's child environment (core/claudeenv.py); a
# timeout or a cancel ends the whole group. Nothing of a prompt, an answer
# or the CLI's error text reaches the log.

import json
import os
import re
import signal
import subprocess
import tempfile
import threading

from core import claudeenv

TIMEOUT = 1800            # seconds per call
VERSION_TIMEOUT = 30
VERSION_RE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,6}")
LOGIN_WORDS = ("not logged in", "please run /login", "invalid api key",
               "oauth token", "authentication_error")

NO_CLAUDE = ("Claude Code is not installed yet: open the AI room's Settings "
             "tab and fetch it.")
NO_LOGIN = ("Claude Code is not logged in: open the AI room's Terminal tab, "
            "type claude and follow the steps.")


class CallError(Exception):
    """A call that gave no answer: a code and a sentence for the user."""

    def __init__(self, code, sentence, usage=None):
        super().__init__(code)
        self.code = code
        self.sentence = sentence
        self.usage = usage or {}


class Answer:
    """What a successful call returns."""

    def __init__(self, text, data, usage, model, cost, refused=False):
        self.text = text
        self.data = data
        self.usage = usage
        self.model = model
        self.cost = cost
        self.refused = refused


def content_blocks(prompt, images=(), documents=()):
    """The user message's blocks: documents, then images, then the text."""
    blocks = []
    for media, data in documents:
        blocks.append({"type": "document", "source": {
            "type": "base64", "media_type": media, "data": data}})
    for media, data in images:
        blocks.append({"type": "image", "source": {
            "type": "base64", "media_type": media, "data": data}})
    blocks.append({"type": "text", "text": prompt})
    return blocks


def command(exe, system_file, model="", effort="", schema=None):
    cmd = [exe, "-p", "--tools", "", "--no-session-persistence",
           "--system-prompt-file", system_file, "--input-format", "stream-json",
           "--output-format", "stream-json", "--verbose"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    return cmd


def kill_group(proc, grace=0):
    """SIGTERM (or SIGKILL at once) to the process's group."""
    try:
        os.killpg(proc.pid, signal.SIGKILL if grace == 0 else signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def parse_result(stdout):
    """The last `result` line of the stream, or None."""
    result = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("type") == "result":
            result = item
    return result


def usage_of(result):
    raw = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    out = {}
    for key in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens"):
        value = raw.get(key, 0)
        out[key] = value if isinstance(value, int) else 0
    return out


def looks_logged_out(text):
    text = (text or "").lower()
    return any(word in text for word in LOGIN_WORDS)


def answer_of(result, returncode, stderr):
    """An Answer or a CallError from the parsed result."""
    if result is None:
        if looks_logged_out(stderr):
            raise CallError("no_login", NO_LOGIN)
        raise CallError("no_answer", "Claude Code ended without an answer "
                        "(exit %s)." % returncode)
    usage = usage_of(result)
    text = result.get("result") if isinstance(result.get("result"), str) else ""
    if result.get("is_error") or result.get("subtype") != "success":
        if looks_logged_out(text):
            raise CallError("no_login", NO_LOGIN, usage)
        detail = " ".join(text.split())[:300]
        raise CallError("claude_error", "Claude Code reported an error (%s)%s"
                        % (str(result.get("subtype") or "error")[:40],
                           ": " + detail if detail else "."), usage)
    models = result.get("modelUsage")
    model = next(iter(models), "") if isinstance(models, dict) else ""
    cost = result.get("total_cost_usd")
    cost = float(cost) if isinstance(cost, (int, float)) else 0.0
    refused = result.get("stop_reason") == "refusal"
    return Answer(text, result.get("structured_output"), usage, model, cost,
                  refused)


class Call:
    """One call; cancel() ends it from another thread."""

    def __init__(self, layout, system, blocks, model="", effort="", schema=None,
                 timeout=TIMEOUT):
        self.layout = layout
        self.system = system
        self.blocks = blocks
        self.model = model
        self.effort = effort
        self.schema = schema
        self.timeout = timeout
        self._proc = None
        self._lock = threading.Lock()
        self.cancelled = False

    def cancel(self):
        with self._lock:
            self.cancelled = True
            proc = self._proc
        if proc is not None:
            kill_group(proc)

    def run(self, exe=None):
        exe = exe or self.layout.claude
        os.makedirs(self.layout.tmp, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ai-call-", dir=self.layout.tmp) as tmp:
            system_file = os.path.join(tmp, ".system.txt")
            with open(system_file, "w", encoding="utf-8") as handle:
                handle.write(self.system or "")
            cwd = os.path.join(tmp, "cwd")
            os.mkdir(cwd, 0o700)
            message = {"type": "user", "message": {"role": "user",
                                                    "content": self.blocks}}
            payload = json.dumps(message, ensure_ascii=False) + "\n"
            cmd = command(exe, system_file, self.model, self.effort, self.schema)
            with self._lock:
                if self.cancelled:
                    raise CallError("cancelled", "Cancelled.")
                self._proc = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, cwd=cwd, start_new_session=True,
                    env=claudeenv.child_env(self.layout), text=True,
                    encoding="utf-8", errors="replace")
            proc = self._proc
            try:
                stdout, stderr = proc.communicate(payload, timeout=self.timeout)
            except subprocess.TimeoutExpired:
                kill_group(proc)
                proc.communicate()
                raise CallError("timeout", "Claude took longer than %d minutes "
                                "and was stopped." % (self.timeout // 60))
            finally:
                if proc.returncode is None:
                    kill_group(proc)
                    proc.wait()
        if self.cancelled:
            raise CallError("cancelled", "Cancelled.")
        return answer_of(parse_result(stdout), proc.returncode, stderr)


def version(layout, exe=None, timeout=VERSION_TIMEOUT):
    """The version `claude --version` prints, or None. Runs in the child
    environment from the room's tmp directory."""
    exe = exe or layout.claude
    if not os.access(exe, os.X_OK):
        return None
    os.makedirs(layout.tmp, mode=0o700, exist_ok=True)
    try:
        done = subprocess.run([exe, "--version"], capture_output=True, text=True,
                              timeout=timeout, cwd=layout.tmp,
                              env=claudeenv.child_env(layout),
                              stdin=subprocess.DEVNULL, errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = VERSION_RE.search(done.stdout or "")
    return found.group(0) if found and done.returncode == 0 else None
