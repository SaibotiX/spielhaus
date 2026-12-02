# rooms/ai/app/link/commands.py — the wrappers `hub`, `hub-pdf`, `butler`
# and `scratchpad` in the room's bin/ (first on PATH in every process the
# room starts), rewritten at every start. Each is three lines of sh that run
# the client from the read-only code mount with `python3 -I` (no PYTHON*
# variables, no user or script folder on the path); hub-pdf also names the
# PDF helper's folder (pylib/) in HUB_PDF_PYLIB, since -I ignores
# PYTHONPATH. A wrapper is written beside its place and renamed over it,
# never through a link.
#
# Claude Code asks before every shell command that no rule allows, and the
# Terminal tab's shell starts in the work folder, so the room also keeps
# the rules Bash(butler:*) and Bash(scratchpad:*) in
# <work>/.claude/settings.json (Claude Code's project settings): added when
# missing, every other key kept as it is. A settings file that is a link,
# not a regular file, over 1 MB or not the expected JSON is left untouched;
# .claude itself is never followed through a link. The file is replaced in
# one step (a fresh file beside it, mode 600, renamed over it).

import json
import os
import secrets
import shlex
import stat
import sys

COMMANDS = (("hub", "hubcli.py", False), ("hub-pdf", "pdftool.py", True),
            ("butler", "butlercli.py", False),
            ("scratchpad", "scratchcli.py", False))
RULES = ("Bash(butler:*)", "Bash(scratchpad:*)")
SETTINGS_DIR = ".claude"
SETTINGS_NAME = "settings.json"
SETTINGS_MAX = 1024 * 1024


def wrapper_text(python, script, pylib=None):
    lines = ["#!/bin/sh",
             "# Written by the AI room at every start (app/link/commands.py).",
             "# It runs the client in the read-only code mount."]
    if pylib is not None:
        lines += ["HUB_PDF_PYLIB=%s" % shlex.quote(pylib), "export HUB_PDF_PYLIB"]
    lines.append('exec %s -I %s "$@"' % (shlex.quote(python), shlex.quote(script)))
    return "\n".join(lines) + "\n"


def write_one(path, text):
    folder = os.path.dirname(path)
    tmp = os.path.join(folder, ".%s.%s.new" % (os.path.basename(path),
                                                secrets.token_hex(6)))
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o700)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
            os.fchmod(out.fileno(), 0o700)
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def write_commands(layout, app_dir, python=None):
    """Every wrapper into layout.bin; returns how many were written (an
    error is logged by its class and skips that one)."""
    python = python or sys.executable or "python3"
    count = 0
    for name, script, wants_lib in COMMANDS:
        text = wrapper_text(python, os.path.join(app_dir, "link", script),
                            layout.pylib if wants_lib else None)
        try:
            write_one(os.path.join(layout.bin, name), text)
            count += 1
        except OSError as error:
            print("ai: error %s" % type(error).__name__, flush=True)
    return count


def read_settings(path):
    """The settings file's JSON object, or None when it is missing; raises
    ValueError when it is not a regular file of at most 1 MB holding a JSON
    object (never read through a link)."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > SETTINGS_MAX:
        raise ValueError("not a small regular file")
    # O_NONBLOCK: a pipe swapped in after the lstat cannot hang the start
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(handle, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("not a regular file")
        raw = source.read(SETTINGS_MAX + 1)
    if len(raw) > SETTINGS_MAX:
        raise ValueError("over 1 MB")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("not a JSON object")
    return value


def with_rules(settings):
    """The settings with every rule of RULES in permissions.allow (the
    missing ones added at the end), or None when all are there already;
    ValueError when permissions or allow has another shape."""
    permissions = settings.get("permissions", {})
    if not isinstance(permissions, dict):
        raise ValueError("permissions is not an object")
    allow = permissions.get("allow", [])
    if not isinstance(allow, list):
        raise ValueError("allow is not a list")
    missing = [rule for rule in RULES if rule not in allow]
    if not missing:
        return None
    changed = dict(settings)
    changed["permissions"] = dict(permissions, allow=allow + missing)
    return changed


def write_settings(path, settings):
    folder = os.path.dirname(path)
    tmp = os.path.join(folder, ".%s.%s.new" % (os.path.basename(path),
                                                secrets.token_hex(6)))
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
            os.fchmod(out.fileno(), 0o600)
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def allow_rules(work_dir):
    """The rules of RULES in <work_dir>/.claude/settings.json: "written",
    "kept" (all were there) or "skipped" (the folder or the file is not
    what it must be). Never raises; an error is logged by its class."""
    try:
        folder = os.path.join(work_dir, SETTINGS_DIR)
        try:
            info = os.lstat(folder)
        except FileNotFoundError:
            os.mkdir(folder, 0o700)
            info = os.lstat(folder)
        if not stat.S_ISDIR(info.st_mode):
            return "skipped"
        path = os.path.join(folder, SETTINGS_NAME)
        settings = read_settings(path)
        changed = with_rules(settings if settings is not None else {})
        if changed is None:
            return "kept"
        write_settings(path, changed)
        return "written"
    except (ValueError, RecursionError):      # not the expected JSON: untouched
        return "skipped"
    except OSError as error:
        print("ai: error %s" % type(error).__name__, flush=True)
        return "skipped"
