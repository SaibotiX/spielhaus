# rooms/ai/app/terminal/sessions.py — sessions on a PTY, at most four, each
# under a name and of a kind: "shell" (the Terminal tab's shell) or "hub" and
# "pdf" (Claude Code started directly for the hub, through the link). The server keeps a session alive while no browser is
# attached (Caddy drops WebSockets on every reload) and keeps its last
# 256 KB of output, replayed when a browser attaches again. One browser is
# attached to a session at a time; a second one takes it over.
#
# The shell is started with subprocess in a new session (its own process
# group) on the PTY's other end; a two-line Python shim makes that end the
# controlling terminal before it becomes the shell, so job control and
# Ctrl-C work. "End session" sends SIGHUP to the group and SIGKILL five
# seconds later. The environment is core/claudeenv.py's: HOME, TMPDIR and
# PATH for Claude Code, the room's secrets removed; a link session adds its
# own HUB_* variables (they never reach a log or an argv). Every session
# also gets AI_TERMINAL, a mark of its own (its name and a random part)
# that the `butler` command passes on: the butler ties the user's code to
# the terminal it was given in, and `on_end` lets the room tell the butler
# when that terminal is gone (link/butlerkey.py).

import fcntl
import os
import re
import secrets
import signal
import struct
import subprocess
import sys
import termios
import threading
import time

from core import claudeenv

MAX_SESSIONS = 4
REPLAY = 256 * 1024
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,15}")
KINDS = ("shell", "hub", "pdf")
ENV_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
FIXED_ENV = ("HOME", "PATH", "TMPDIR", "AI_TERMINAL") + claudeenv.REMOVED
END_GRACE = 5.0
SHIM = ("import fcntl, os, sys, termios\n"
        "fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execvp(sys.argv[1], sys.argv[1:])")


class TooMany(Exception):
    """Four sessions run already."""


class Session:
    def __init__(self, name, argv, cwd, env, kind="shell"):
        self.name = name
        self.kind = kind
        self.mark = env.get("AI_TERMINAL", "")
        self.started = time.time()
        self._lock = threading.Lock()
        self._buffer = bytearray()
        self._client = None
        self.alive = True
        self.exit_code = None
        self.on_end = None
        master, slave = os.openpty()
        self.master = master
        self.resize(100, 30)
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-I", "-S", "-c", SHIM] + list(argv),
                stdin=slave, stdout=slave, stderr=slave, cwd=cwd, env=env,
                start_new_session=True, close_fds=True)
        except Exception:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self._reader = threading.Thread(target=self._read, daemon=True,
                                        name="ai-term-" + name)
        self._reader.start()

    # -- output ---------------------------------------------------------------------

    def _read(self):
        while True:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                data = b""
            if not data:
                break
            with self._lock:
                self._buffer += data
                if len(self._buffer) > REPLAY:
                    del self._buffer[:len(self._buffer) - REPLAY]
                client = self._client
            if client is not None:
                try:
                    client.output(data)
                except Exception:  # a gone browser detaches
                    self.detach(client)
        self.exit_code = self.proc.wait()
        with self._lock:
            self.alive = False
            client, self._client = self._client, None
        try:
            os.close(self.master)
        except OSError:
            pass
        if client is not None:
            try:
                client.ended()
            except Exception:
                pass
        if self.on_end is not None:
            self.on_end(self)

    def replay(self):
        with self._lock:
            return bytes(self._buffer)

    def attach(self, client):
        """Make `client` (with output(bytes), ended() and taken()) the one
        attached; returns the replay buffer to send it first."""
        with self._lock:
            old, self._client = self._client, client
            snapshot = bytes(self._buffer)
        if old is not None and old is not client:
            try:
                old.taken()
            except Exception:
                pass
        return snapshot

    def detach(self, client):
        with self._lock:
            if self._client is client:
                self._client = None

    def attached(self):
        with self._lock:
            return self._client is not None

    # -- input ----------------------------------------------------------------------

    def write(self, data):
        view = memoryview(data)
        while view and self.alive:
            try:
                written = os.write(self.master, view)
            except BlockingIOError:
                time.sleep(0.01)
                continue
            except OSError:
                return
            view = view[written:]

    def resize(self, cols, rows):
        cols = max(2, min(500, int(cols)))
        rows = max(2, min(200, int(rows)))
        try:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ,
                        struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass

    def end(self, grace=END_GRACE):
        """SIGHUP to the shell's group, SIGKILL after `grace` seconds."""
        self._signal(signal.SIGHUP)

        def later():
            time.sleep(grace)
            if self.proc.poll() is None:
                self._signal(signal.SIGKILL)

        threading.Thread(target=later, daemon=True).start()

    def _signal(self, number):
        try:
            os.killpg(self.proc.pid, number)
        except (ProcessLookupError, PermissionError):
            pass

    def info(self):
        return {"name": self.name, "kind": self.kind, "alive": self.alive,
                "attached": self.attached(),
                "started": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                         time.gmtime(self.started))}


class Sessions:
    """The named sessions. `argv` is the shell to start (bash -l on the
    server; a test may pass /bin/sh)."""

    def __init__(self, layout, argv=("bash", "-l"), cwd=None, on_end=None):
        self.layout = layout
        self.argv = list(argv)
        self.cwd = cwd or layout.work
        self.on_end = on_end            # on_end(session), after a session has ended
        self._lock = threading.Lock()
        self._sessions = {}

    def env(self):
        # The two BASH_ values are Claude Code's own: a command it runs in a
        # terminal may take ten minutes before it is stopped (the default
        # is two). An errand of the butler that follows a download waits up
        # to nine.
        return claudeenv.child_env(self.layout, extra={
            "TERM": "xterm-256color", "COLORTERM": "truecolor",
            "SHELL": "/bin/bash", "BASH_DEFAULT_TIMEOUT_MS": "600000",
            "BASH_MAX_TIMEOUT_MS": "600000"})

    def get(self, name):
        with self._lock:
            session = self._sessions.get(name)
        return session if session is not None and session.alive else None

    def open(self, name):
        """The live session `name`, started (the shell) when there is none."""
        return self.start(name)[0]

    def start(self, name, argv=None, extra_env=None, cwd=None, kind="shell",
              prepare=None):
        """(session, created): the live session `name`, or a new one running
        `argv` (default the shell) in `cwd` (default the work folder) with
        the child environment plus `extra_env` (never HOME, PATH, TMPDIR or
        a removed name). `prepare()` runs under the lock just before a new
        session starts (and not for a live one)."""
        if not NAME_RE.fullmatch(name or ""):
            raise ValueError("name")
        if kind not in KINDS:
            raise ValueError("kind")
        extra = dict(extra_env or {})
        for key, value in extra.items():
            if (not isinstance(key, str) or not ENV_NAME_RE.fullmatch(key)
                    or key in FIXED_ENV or not isinstance(value, str)):
                raise ValueError("env")
        with self._lock:
            session = self._sessions.get(name)
            if session is not None and session.alive:
                return session, False
            live = [s for s in self._sessions.values() if s.alive]
            if len(live) >= MAX_SESSIONS:
                raise TooMany()
            folder = cwd or self.cwd
            os.makedirs(folder, mode=0o700, exist_ok=True)
            try:
                self.layout.ensure_profile()
            except OSError as error:
                print("ai: error %s" % type(error).__name__, flush=True)
            if prepare is not None:
                prepare()
            env = self.env()
            env.update(extra)
            env["AI_TERMINAL"] = "%s-%s" % (name, secrets.token_hex(8))
            session = Session(name, list(argv) if argv else self.argv, folder, env,
                              kind=kind)
            session.on_end = self._forget
            self._sessions[name] = session
            return session, True

    def _forget(self, session):
        with self._lock:
            if self._sessions.get(session.name) is session:
                del self._sessions[session.name]
        if self.on_end is not None:
            try:
                self.on_end(session)
            except Exception as error:  # a hook never breaks the reader
                print("ai: error %s" % type(error).__name__, flush=True)

    def list(self):
        with self._lock:
            sessions = sorted(self._sessions.values(), key=lambda s: s.started)
        return [s.info() for s in sessions if s.alive]

    def end(self, name, grace=END_GRACE):
        session = self.get(name)
        if session is None:
            return False
        session.end(grace)
        return True

    def end_all(self, grace=0.5):
        with self._lock:
            sessions = list(self._sessions.values())
        for session in sessions:
            session.end(grace)
