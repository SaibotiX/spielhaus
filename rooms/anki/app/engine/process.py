# rooms/anki/app/engine/process.py — starts the engine: Anki's own Python
# (from the official build, unpacked read-only by init.sh) running the
# room's bridge (app/bridge/main.py). This is the only file of the room that
# starts a process.
#
# The two talk over a socket pair made here; the engine inherits its end by
# number and nothing else can open it. The engine gets an environment of its
# own, built below, with no secret of the room in it: not the page's
# password, not the API key. It runs as the same user in the same container,
# so main.py also closes the room's own process to it (seal_process). The
# engine's standard output goes nowhere; the last lines of its standard
# error are kept in memory for the page behind the login (they can quote a
# card, so they never reach the container's log).

import collections
import os
import socket
import subprocess
import threading

LINES_KEPT = 200
LINE_MAX = 2000
START = ("python", "bin", "python3")
BRIDGE = ("bridge", "main.py")


class Build:
    """The unpacked official build: where its Python, its packages and its
    web files are, and which version init.sh says it is."""

    def __init__(self, app_dir):
        self.tree = os.path.join(app_dir, "tree")
        self.python = os.path.join(self.tree, *START)
        self.packages = os.path.join(self.tree, "app_packages")
        self.web = os.path.join(self.packages, "_aqt", "data", "web")
        self._pin = os.path.join(app_dir, "PIN")

    def installed(self):
        return (os.path.isfile(self.python) and os.access(self.python, os.X_OK)
                and os.path.isfile(os.path.join(self.packages, "anki", "_rsbridge.so")))

    def version(self):
        """The version on the PIN line init.sh wrote, or ""."""
        try:
            with open(self._pin, encoding="utf-8") as handle:
                return handle.read(200).split(" ")[0].strip()
        except (OSError, UnicodeDecodeError):
            return ""


def environment(build, data_dir, endpoint, lang, tz):
    """Everything the engine is told, and nothing else of the room's."""
    home = os.path.join(data_dir, "engine-home")
    scratch = os.path.join(data_dir, "tmp")
    for folder in (home, scratch):
        os.makedirs(folder, mode=0o700, exist_ok=True)
    env = {"PATH": "/usr/bin:/bin", "HOME": home, "TMPDIR": scratch, "LANG": "C.UTF-8",
           "ANKI_ENGINE_PACKAGES": build.packages, "ANKI_ENGINE_DATA": data_dir,
           "ANKI_ENGINE_ENDPOINT": endpoint, "ANKI_ENGINE_LANG": lang}
    if tz:
        env["TZ"] = tz
    return env


class Process:
    """One run of the engine."""

    def __init__(self, build, app_dir, env, cwd):
        self._command = [build.python, "-I", "-S", "-B", os.path.join(app_dir, *BRIDGE)]
        self._env = env
        self._cwd = cwd
        self._child = None
        self.lines = collections.deque(maxlen=LINES_KEPT)

    def start(self):
        """Start it; the room's end of the socket pair."""
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._child = subprocess.Popen(
                self._command + [str(theirs.fileno())], pass_fds=(theirs.fileno(),),
                env=self._env, cwd=self._cwd, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError:
            ours.close()
            raise
        finally:
            theirs.close()
        threading.Thread(target=self._listen, args=(self._child.stderr,), name="anki-engine-err",
                         daemon=True).start()
        return ours

    def _listen(self, stream):
        try:
            for raw in stream:
                self.lines.append(raw.decode("utf-8", "replace").rstrip("\n")[:LINE_MAX])
        except (OSError, ValueError):
            pass

    def running(self):
        return self._child is not None and self._child.poll() is None

    def wait(self, seconds):
        """Wait for its end; True when it ended."""
        if self._child is None:
            return True
        try:
            self._child.wait(seconds)
        except subprocess.TimeoutExpired:
            return False
        return True

    def kill(self):
        if self.running():
            self._child.kill()
            self.wait(5)
