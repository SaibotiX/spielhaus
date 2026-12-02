# rooms/koreader/app/reader/process.py — KOReader as a process of the room:
# its start, its end, and what the pages are told about it.
#
# KOReader is the unpacked, verified build under <app>/tree (init.sh put it
# there and wrote <app>/PIN; the folder is mounted read-only). It is started
# as `./reader.lua` in its own folder with a small environment of its own:
# no window (SDL's offscreen driver), its data in <data>/koreader, the
# library as its home folder, what the operator handed in (plugins, dictionaries,
# fonts) where it lies under <hand>, and the number of the bridge's socket.
# The room's password and key are not in it. Before every start the room's
# two patches (the bridge, and what is being read) are copied anew into
# KOReader's patches folder, and a switch that turns all patches off is
# removed (without the bridge nobody sees KOReader).
#
# The states: missing (no KOReader was handed in), stopped, starting (the
# process runs, the patch has not said hello), running, stopping. KOReader
# starts when a page opens and is closed, as its window's close button
# would close it, when no page has been open for `idle` seconds: it saves
# the place in the book, and the server gets its memory back. An exit with
# code 85 is KOReader's own "restart" and starts it again. Its own output
# can name books, so it never reaches the room's log: the last lines are
# kept in memory for the room's page. The room is the container's first
# process, so it also collects the ended helpers KOReader leaves behind.

import collections
import os
import re
import signal
import socket
import subprocess
import threading
import time

from reader import bridge as bridgemod
from reader import reading as readingmod

# The room's patches, in the order KOReader runs them (by name): the bridge
# (screen and input), then what is being read, which builds on the bridge.
PATCH_NAMES = ("2-spielhaus-bridge.lua", "2-spielhaus-lend.lua")
RESTART_CODE = 85
HELLO_WAIT = 45.0                 # seconds for the patch's hello after a start
QUIT_WAIT = 12.0                  # seconds KOReader gets to close by itself
LOG_LINES = 400
LOG_WIDTH = 400
WATCH_EVERY = 15.0
_VERSION_RE = re.compile(r"[A-Za-z0-9._+-]{1,80}")
_SHA_RE = re.compile(r"[0-9a-f]{64}")


def log(line):
    print(line, flush=True)


class Reader:
    """KOReader and its state. Methods may be called from any thread."""

    def __init__(self, settings, screen, patch_dir):
        self.settings = settings
        self.screen = screen
        self.patch_dir = patch_dir    # the folder the room's patches lie in
        self.reading = readingmod.Reading(settings.library_dir)
        self.tree = os.path.join(settings.app_dir, "tree", "lib", "koreader")
        self.home = os.path.join(settings.data_dir, "koreader")      # KOReader's own folder
        self.lock = threading.RLock()
        self.state = "stopped"
        self.proc = None
        self.bridge = None
        self.exit_code = None         # of the last end
        self.ended_by = ""            # "page", "idle", "room", "itself", "bridge"
        self.version = ""             # what the patch said hello with
        self.started = 0.0
        self.lines = collections.deque(maxlen=LOG_LINES)
        self.lines_lock = threading.Lock()
        self.gone = threading.Event()     # set when the last KOReader has been cleared away
        self.gone.set()
        self.viewers = 0
        self.alone_since = time.monotonic()
        self.wanted = None            # the size the pages asked for last
        self.touched = False          # the page in use is touched and has no keyboard
        self.closing = False          # the room itself is going down

    # --- what is there --------------------------------------------------------

    def installed(self):
        return (os.path.isfile(os.path.join(self.tree, "reader.lua"))
                and os.path.isfile(os.path.join(self.tree, "luajit")))

    def pin(self):
        """The version and SHA-256 init.sh wrote beside the unpacked build."""
        try:
            with open(os.path.join(self.settings.app_dir, "PIN"), "r",
                      encoding="ascii") as handle:
                words = handle.read(300).split()
        except (OSError, UnicodeDecodeError):
            return {"version": "", "sha256": ""}
        if (len(words) == 2 and _VERSION_RE.fullmatch(words[0])
                and _SHA_RE.fullmatch(words[1])):
            return {"version": words[0], "sha256": words[1]}
        return {"version": "", "sha256": ""}

    def handed(self):
        """What was handed in, as counts and plugin folder names."""
        def names(folder, suffix=""):
            try:
                return sorted(name for name in os.listdir(os.path.join(self.settings.hand_dir, folder))
                              if name.endswith(suffix) and not name.startswith("."))
            except OSError:
                return []
        return {"plugins": names("plugins", ".koplugin"),
                "dictionaries": len(names("dict")), "fonts": len(names("fonts"))}

    def status(self):
        with self.lock:
            state = self.state
            if state == "stopped" and not self.installed():
                state = "missing"
            return {"state": state, "exit": self.exit_code, "by": self.ended_by,
                    "version": self.version, "viewers": self.viewers,
                    "typing": self.screen.typing}

    # --- the start ------------------------------------------------------------

    def _environment(self, bridge_fd):
        settings = self.settings
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LC_ALL": "C.UTF-8",
            "HOME": os.path.join(settings.data_dir, "home"),
            "KO_MULTIUSER": "1",                    # the desktop flavour of the SDL device
            "KO_HOME": self.home,
            "XDG_DOCUMENTS_DIR": settings.library_dir,
            "SDL_VIDEODRIVER": "offscreen",
            "SDL_AUDIODRIVER": "dummy",
            "SPIELHAUS_BRIDGE_FD": str(bridge_fd),
        }
        if settings.tz:
            env["TZ"] = settings.tz
        if settings.offline:
            env["SPIELHAUS_OFFLINE"] = "1"
        hand = settings.hand_dir
        if os.path.isdir(os.path.join(hand, "plugins")):
            env["SPIELHAUS_PLUGINS"] = os.path.join(hand, "plugins")
        if os.path.isdir(os.path.join(hand, "dict")):
            env["STARDICT_DATA_DIR"] = os.path.join(hand, "dict")
        if os.path.isdir(os.path.join(hand, "fonts")):
            env["XDG_DATA_HOME"] = hand             # KOReader looks in $XDG_DATA_HOME/fonts
        return env

    def _prepare(self):
        """KOReader's folders, and the room's patches written anew."""
        patches = os.path.join(self.home, "patches")
        for folder in (os.path.join(self.settings.data_dir, "home"), self.home, patches):
            os.makedirs(folder, mode=0o700, exist_ok=True)
        try:
            os.remove(os.path.join(patches, ".patches_disabled"))
        except OSError:
            pass
        for name in PATCH_NAMES:
            with open(os.path.join(self.patch_dir, name), "rb") as handle:
                patch = handle.read()
            target = os.path.join(patches, name)
            new = target + ".new"
            try:
                os.remove(new)
            except OSError:
                pass
            fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(patch)
            os.replace(new, target)

    def start(self):
        """Start KOReader when it is neither running nor missing; True when
        a start was made."""
        with self.lock:
            if self.closing or self.state in ("starting", "running", "stopping"):
                return False
            if not self.installed():
                self.screen.tell()
                return False
            try:
                self._prepare()
                ours, theirs = socket.socketpair()
            except OSError as error:
                log("koreader: reader not started (%s)" % type(error).__name__)
                return False
            try:
                proc = subprocess.Popen(
                    ["./reader.lua"], cwd=self.tree,
                    env=self._environment(theirs.fileno()),
                    pass_fds=(theirs.fileno(),), stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    start_new_session=True)
            except OSError as error:
                ours.close()
                theirs.close()
                log("koreader: reader not started (%s)" % type(error).__name__)
                return False
            theirs.close()
            bridge = bridgemod.Bridge(ours, self.screen, on_hello=self._hello,
                                      on_shown=self.reading.deliver)
            self.proc, self.bridge = proc, bridge
            self.state, self.exit_code, self.ended_by = "starting", None, ""
            self.version = ""
            self.started = time.monotonic()
            with self.lines_lock:
                self.lines.clear()
            gone = self.gone = threading.Event()
            for target, name, args in ((self._pump, "koreader-bridge", (proc, bridge)),
                                       (self._read_output, "koreader-output", (proc,)),
                                       (self._wait, "koreader-wait", (proc, bridge, gone))):
                threading.Thread(target=target, args=args, name=name, daemon=True).start()
        log("koreader: reader starting")
        self.screen.tell()
        return True

    def _hello(self, text):
        with self.lock:
            if self.state == "starting":
                self.state = "running"
            self.version = text.partition(" ")[2][:80]
            wanted, bridge, touched = self.wanted, self.bridge, self.touched
        log("koreader: reader running")
        if bridge:
            bridge.send(bridgemod.input_line(touched))
        if wanted and bridge:
            bridge.send(bridgemod.size_line(*wanted))
        self.screen.tell()

    def _pump(self, proc, bridge):
        if bridge.pump() == "broken":
            log("koreader: the bridge was not kept; reader stopped")
            self._end(proc, "bridge")

    def _read_output(self, proc):
        for raw in proc.stdout:
            line = raw[:LOG_WIDTH].decode("utf-8", "replace").rstrip()
            with self.lines_lock:
                self.lines.append(line)
        proc.stdout.close()

    def _wait(self, proc, bridge, gone):
        code = proc.wait()
        bridge.close()
        self.screen.clear()
        with self.lock:
            # KOReader's own "restart" (85), or a page that opened while an
            # idle KOReader was being closed: start again
            again = not self.closing and (
                (code == RESTART_CODE and self.state != "stopping")
                or (self.ended_by == "idle" and self.viewers > 0))
            if not self.ended_by:
                self.ended_by = "itself"
            self.state, self.exit_code = "stopped", code
            self.proc = self.bridge = None
        log("koreader: reader ended code=%d after %d s" % (code, time.monotonic() - self.started))
        gone.set()
        self.screen.tell()
        if again:
            self.start()

    # --- the end --------------------------------------------------------------

    def _end(self, proc, by):
        """Close KOReader as its window's close button would, then insist."""
        with self.lock:
            if self.proc is not proc or self.state == "stopping":
                return
            self.state, self.ended_by = "stopping", by
            bridge = self.bridge
        self.screen.tell()
        if bridge is not None and by != "bridge":
            bridge.send(bridgemod.QUIT_LINE)
        for wait, sig in ((QUIT_WAIT if by != "bridge" else 0.0, signal.SIGTERM),
                          (5.0, signal.SIGKILL)):
            try:
                proc.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(proc.pid, sig)      # its own session: KOReader and what it started
            except OSError:
                pass
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            pass

    def stop(self, by="page"):
        """Close KOReader and wait until it is cleared away; False when
        none ran."""
        with self.lock:
            proc, gone = self.proc, self.gone
        if proc is None:
            return False
        self._end(proc, by)
        gone.wait(10.0)
        return True

    def restart(self):
        self.stop("page")
        return self.start()

    def close(self):
        """The room goes down: KOReader first, so that it saves its place."""
        with self.lock:
            self.closing = True
        self.stop("room")

    # --- the pages --------------------------------------------------------------

    def send(self, line):
        with self.lock:
            bridge = self.bridge if self.state == "running" else None
        return bridge.send(line) if bridge is not None else False

    def shown(self, start, far, with_text):
        """What KOReader shows (reading.Reading.answer()), or None when it
        does not run or does not say in time."""
        ident = self.reading.question()
        asked = self.send(bridgemod.shown_line(ident, start, far, with_text))
        return self.reading.answer(ident, readingmod.WAIT if asked else 0)

    def open_book(self, path):
        """Have KOReader open the file at `path`; False when it does not run."""
        return self.send(bridgemod.open_line(path))

    def want_size(self, width, height):
        with self.lock:
            self.wanted = (width, height)
        self.send(bridgemod.size_line(width, height))

    def set_input(self, touched):
        with self.lock:
            self.touched = bool(touched)
        self.send(bridgemod.input_line(touched))

    def viewer_joined(self):
        """A page opened: KOReader starts for it."""
        with self.lock:
            self.viewers += 1
        self.start()

    def viewer_left(self):
        with self.lock:
            self.viewers = max(0, self.viewers - 1)
            self.alone_since = time.monotonic()
        self.screen.tell()

    def output(self):
        """KOReader's own last lines, for the room's page only."""
        with self.lines_lock:
            return "\n".join(self.lines)

    # --- the watch ----------------------------------------------------------------

    def watch_once(self):
        """Every 15 s: collect ended helpers, give up on a start that never
        said hello, and close KOReader when nobody has looked for `idle`."""
        self._reap()
        with self.lock:
            proc, state = self.proc, self.state
            waited = time.monotonic() - self.started
            alone = time.monotonic() - self.alone_since if self.viewers == 0 else 0.0
        if proc is None:
            return
        if state == "starting" and waited > HELLO_WAIT:
            log("koreader: the bridge patch did not answer; reader stopped")
            self._end(proc, "bridge")
        elif state == "running" and self.settings.idle and alone > self.settings.idle:
            self._end(proc, "idle")

    def _reap(self):
        """Collect processes that ended and are nobody's any more (helpers
        KOReader started and left). KOReader itself is left to its waiter."""
        while True:
            try:
                info = os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            except (ChildProcessError, OSError):
                return
            if info is None:
                return
            with self.lock:
                ours = self.proc is not None and info.si_pid == self.proc.pid
            if ours:
                return
            try:
                os.waitpid(info.si_pid, os.WNOHANG)
            except (ChildProcessError, OSError):
                return

    def watch(self):
        while True:
            time.sleep(WATCH_EVERY)
            try:
                self.watch_once()
            except Exception as error:  # the watch must go on
                log("koreader: error %s" % type(error).__name__)
