"""The client that runs each call through the local Claude Code CLI (`claude -p`) on the user's claude.ai login
(the subscription, no API key); unitpipe.Project.client returns it.
From one-call-per-unit (https://github.com/SaibotiX/one-call-per-unit, MIT).

It offers the small interface unitpipe.Caller uses: `client.messages.stream(**kw)` as a context manager whose
`get_final_message()` returns an object with `.content[0].text` (the JSON), `.usage` and `.model`.

How one call runs: system prompt -> --system-prompt-file; user content blocks (text + base64 images) -> one
stream-json user message on stdin; schema -> --json-schema; no tools; empty temp dir as cwd (no CLAUDE.md, no
memory); an API key variable in the environment (and the AI room's own secrets) removed so the CLI uses the
claude.ai login. A missing or refused login raises NotLoggedIn, which stops the round at once.
A retry conversation (assistant answer + validation feedback) is folded into one user message, because the CLI
takes no assistant turns as input.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from types import SimpleNamespace
from typing import Any

TIMEOUT = 1800          # seconds per call (long answers at effort high take 1-3 min)
RETRY_WAIT = (10, 60)   # seconds before the 2nd and 3rd try of a call the CLI failed (without these one network
#                         blip or overload leaves a unit failed until the next run)


class NotLoggedIn(RuntimeError):
    """Claude Code is not logged in (or its login was refused): no retry, the round stops."""


LOGIN_WORDS = ("not logged in", "please run /login", "invalid api key", "oauth token", "authentication_error")
REMOVED_ENV = ("ANTHROPIC_API_KEY", "AI_PASSWORD", "AI_API_KEY")


def _logged_out(text: str) -> bool:
    text = (text or "").lower()
    return any(w in text for w in LOGIN_WORDS)


def _blocks(content: Any) -> list[dict[str, Any]]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content)


def _flatten(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[user, assistant, user, ...] -> one user content list (the CLI takes only user turns)."""
    out = _blocks(messages[0]["content"])
    for m in messages[1:]:
        text = "".join(b.get("text", "") for b in _blocks(m["content"]) if b.get("type") == "text")
        who = "Your previous answer" if m["role"] == "assistant" else "Feedback on it"
        out.append({"type": "text", "text": f"{who}:\n{text}"})
    return out


class _Stream:
    def __init__(self, kw: dict[str, Any]):
        self.kw = kw

    def __enter__(self) -> "_Stream":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def get_final_message(self) -> Any:
        for wait in (*RETRY_WAIT, None):
            try:
                return self._once()
            except NotLoggedIn:
                raise
            except (RuntimeError, subprocess.TimeoutExpired) as e:
                if wait is None or isinstance(e, subprocess.TimeoutExpired) or "not found on PATH" in str(e):
                    raise RuntimeError(str(e)) from e
                time.sleep(wait)

    def _once(self) -> Any:
        kw = self.kw
        system = kw["system"]
        oc = kw.get("output_config", {})
        schema = oc.get("format", {}).get("schema")
        exe = shutil.which("claude")
        if not exe:
            raise RuntimeError("claude CLI not found on PATH")
        with tempfile.TemporaryDirectory(prefix="unitpipe-cli-") as tmp:
            sp = os.path.join(tmp, "system.txt")
            with open(sp, "w", encoding="utf-8") as f:
                f.write(system)
            cmd = [exe, "-p", "--model", kw["model"], "--tools", "", "--no-session-persistence",
                   "--system-prompt-file", sp, "--input-format", "stream-json",
                   "--output-format", "stream-json", "--verbose"]
            if oc.get("effort"):
                cmd += ["--effort", oc["effort"]]
            if schema:
                cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
            msg = {"type": "user", "message": {"role": "user", "content": _flatten(kw["messages"])}}
            env = {k: v for k, v in os.environ.items() if k not in REMOVED_ENV}
            proc = subprocess.run(cmd, input=json.dumps(msg, ensure_ascii=False) + "\n", capture_output=True,
                                  text=True, cwd=tmp, env=env, timeout=TIMEOUT)
        result = None
        for line in proc.stdout.splitlines():
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") == "result":
                result = d
        if not result:
            if _logged_out(proc.stderr):
                raise NotLoggedIn("Claude Code is not logged in: run claude in a terminal and log in")
            raise RuntimeError(f"claude CLI gave no result (exit {proc.returncode}): {proc.stderr.strip()[-500:]}")
        if result.get("is_error") or result.get("subtype") != "success":
            if _logged_out(str(result.get("result"))):
                raise NotLoggedIn("Claude Code is not logged in: run claude in a terminal and log in")
            raise RuntimeError(f"claude CLI error ({result.get('subtype')}): {str(result.get('result'))[:500]}")
        data = result.get("structured_output")
        text = json.dumps(data, ensure_ascii=False) if data is not None else (result.get("result") or "")
        u = result.get("usage") or {}
        usage = SimpleNamespace(**{k: u.get(k, 0) or 0 for k in
                                   ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")})
        model = next(iter(result.get("modelUsage") or {}), kw["model"])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], usage=usage,
                               model=model, cli_cost_usd=result.get("total_cost_usd"))


class _Messages:
    def stream(self, **kw: Any) -> _Stream:
        return _Stream(kw)


class ClaudeCLIClient:
    def __init__(self) -> None:
        self.messages = _Messages()
