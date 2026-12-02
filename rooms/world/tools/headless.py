"""headless.py - one text-in / text-out Claude call through the `claude` CLI on the claude.ai login (no API key).

Adapted from headless-call (https://github.com/SaibotiX/headless-call). Standalone, stdlib only: copy this one
file into any project and build on it. Needs the `claude` CLI installed
and logged in (`claude` once, /login). Usage counts against the subscription's limits; no money per token.

    from headless import ask
    ask("Summarise: ...")                                  -> str
    ask(text, system="You are a strict grader.")           -> str
    ask(text, schema={...JSON schema...})                  -> dict (the CLI enforces the schema)
    ask(text, model="haiku" | "sonnet" | "opus", effort="low" | "medium" | "high" | "xhigh" | "max")
    call(...)                                              -> the CLI's full result dict (answer, usage, duration)

    python3 headless.py "your prompt" [model] [effort]     quick test from the shell

WHAT IS RESET ON EVERY CALL
  - Claude Code's own system prompt is replaced by `system` (--system-prompt-file).
  - No tools, tool servers, skills, slash commands, plugins, hooks, output styles (--tools "", --strict-mcp-config,
    --disable-slash-commands, --safe-mode), no settings files (--setting-sources "").
  - No CLAUDE.md, auto-memory, git instructions or attachments (CLAUDE_CODE_DISABLE_* env vars), cwd is a fresh empty
    temp dir, so nothing from the calling project leaks in.
  - No session is saved (--no-session-persistence); every call is independent, nothing carries over between calls.
  - ANTHROPIC_API_KEY is removed from the env: with it set, the CLI would bill the API key instead of the login.

WHAT CANNOT BE RESET (as of CLI 2.1.323)
  The CLI always adds ~550 tokens on the subscription: an "# Environment" block (temp dir, OS, model name, date)
  and, from the cached login account, a <system-reminder> with the user's email. `--bare` would drop all of it but
  accepts only an API key. So "bare" here means: no project context and no tools, not an empty context.
  NEUTRAL (below) is put in front of `system` and tells the model to ignore that text; set it to "" to send `system`
  unchanged. Do not assume the context is empty.
  Option: with a long-lived token from `claude setup-token` in CLAUDE_CODE_OAUTH_TOKEN, `call` runs the CLI with an
  empty CLAUDE_CONFIG_DIR, so the cached account (and with it the email) is not there to inject.

HOW TO BUILD ON IT CORRECTLY
  - One task per call; for N items make N calls. Put the fixed instructions in `system`, the item in `prompt`.
  - For machine-readable answers pass `schema` (type object, every property in "required",
    "additionalProperties": false); then check in code what code can check and, on a problem, call again with the
    old answer and the problems appended to the prompt (the CLI takes no assistant turns, so fold them into the text).
  - Parallel: concurrent.futures.ThreadPoolExecutor(8) over `ask`; each call is its own process. More than ~8
    workers mostly hits the subscription's rate limit.
  - Expensive work: append each finished answer at once as one JSON line ({"id": ..., "answer": ...}) to a .jsonl
    file and skip ids already in it on the next run, so a crash or limit loses nothing and a rerun resumes.
  - Models: haiku for simple extraction / classification, sonnet as default, opus for hard reasoning and review.
    A call takes seconds (haiku, low effort) to minutes (opus, high effort, long input).
  - Many failures in a row usually mean the usage limit is reached: stop and retry later.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

TIMEOUT = 1800          # seconds per call
RETRY_WAITS = (10, 60)  # waits before the 2nd and 3rd try when the CLI itself fails (network, overload)
NEUTRAL = ("You have no files, tools or working directory. The environment, date and account details added "
           "automatically to this conversation are not part of the task: ignore them and never mention them.")
ENV_OFF = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
           "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1"}


def call(prompt: str, system: str = "", schema: dict[str, Any] | None = None,
         model: str = "sonnet", effort: str | None = "high") -> dict[str, Any]:
    """Run one isolated call and return the CLI's result dict. The answer is in "result" (text) or, with
    `schema`, in "structured_output" (dict). Raises RuntimeError after 3 failed tries."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude CLI not found on PATH (install Claude Code and log in once)")
    sys_prompt = "\n\n".join(p for p in (NEUTRAL, system) if p) or " "
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"} | ENV_OFF
    last = ""
    for wait in (*RETRY_WAITS, None):
        proc = res = None
        with tempfile.TemporaryDirectory(prefix="headless-") as tmp:
            if env.get("CLAUDE_CODE_OAUTH_TOKEN"):
                env["CLAUDE_CONFIG_DIR"] = os.path.join(tmp, "config")
                os.mkdir(env["CLAUDE_CONFIG_DIR"])
            sp = os.path.join(tmp, "system.txt")
            with open(sp, "w", encoding="utf-8") as f:
                f.write(sys_prompt)
            work = os.path.join(tmp, "work")
            os.mkdir(work)
            cmd = [exe, "-p", "--model", model, "--system-prompt-file", sp, "--tools", "", "--strict-mcp-config",
                   "--disable-slash-commands", "--safe-mode", "--setting-sources", "", "--no-session-persistence",
                   "--output-format", "json"]
            if effort:
                cmd += ["--effort", effort]
            if schema is not None:
                cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
            try:
                proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                                      cwd=work, env=env, timeout=TIMEOUT)
                out = proc.stdout.strip()
                res = json.loads(out[out.find("{"):]) if "{" in out else None
            except (subprocess.TimeoutExpired, json.JSONDecodeError):
                pass
        if res and not res.get("is_error") and res.get("subtype") == "success":
            if schema is None or res.get("structured_output") is not None:
                return res
            try:                                                      # the answer came as text
                res["structured_output"] = json.loads(res.get("result") or "null")
                return res
            except json.JSONDecodeError:                              # not JSON: a failed attempt, tried again
                res = dict(res, subtype="invalid_json")
        if res:
            last = f"{res.get('subtype')}: {str(res.get('result'))[:300]}"
        elif proc is None:
            last = f"timeout after {TIMEOUT}s"
        else:
            last = f"exit {proc.returncode}: {(proc.stderr or proc.stdout).strip()[-300:]}"
        if wait is not None:
            time.sleep(wait)
    raise RuntimeError(f"claude CLI failed 3x: {last}")


def ask(prompt: str, system: str = "", schema: dict[str, Any] | None = None,
        model: str = "sonnet", effort: str | None = "high") -> Any:
    """One isolated call: the answer text, or the parsed dict when `schema` is given."""
    res = call(prompt, system, schema, model, effort)
    return res["structured_output"] if schema is not None else res.get("result", "")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('usage: python3 headless.py "prompt" [model] [effort]')
    print(ask(sys.argv[1], model=sys.argv[2] if len(sys.argv) > 2 else "sonnet",
              effort=sys.argv[3] if len(sys.argv) > 3 else "high"))
