# rooms/vlc/app/engine/process.py — starts VLC and holds it. This is the
# only file of the room that starts a process.
#
# A run of VLC opens a film that came from the internet, so it is kept at
# arm's length. It gets only the environment it is handed (engine/build.py:
# nothing of the room's in it) and only the open files it is handed by
# number: the film itself, already opened by the room, and the pipes it
# writes into. It is given no path of the library and no name of a film. Its
# standard error is read here only so that the pipe never fills, and dropped,
# never passed on: a film's own tags could stand in it.
#
# Held back means frozen: when the room has enough of a film in hand, VLC is
# stopped where it stands (SIGSTOP) and let go on later (SIGCONT). VLC knows
# nothing of it and keeps no time meanwhile, so what it writes afterwards
# fits what it wrote before. A run that is no longer wanted is killed
# outright: it holds nothing that would need a tidy end, and a run that is
# frozen or busy does not listen to a polite signal.

import os
import signal
import subprocess
import threading

NICE = 5                     # a run gives way to the room's own answers
OOM_SCORE = "600"            # and is what the kernel ends first when memory runs out


class Process:
    """One run of VLC."""

    def __init__(self, command, env, keep=(), cwd="/", capture=False):
        # keep: the numbers of the open files the run inherits; capture: its
        # standard output is wanted (it is read with `first_line`)
        self._command = list(command)
        self._env = dict(env)
        self._keep = tuple(keep)
        self._cwd = cwd
        self._capture = capture
        self._child = None
        self._frozen = False
        self._lock = threading.Lock()

    def start(self):
        self._child = subprocess.Popen(
            self._command, env=self._env, cwd=self._cwd, pass_fds=self._keep,
            stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
            stdout=subprocess.PIPE if self._capture else subprocess.DEVNULL)
        pid = self._child.pid
        try:
            os.setpriority(os.PRIO_PROCESS, pid, NICE)
            with open("/proc/%d/oom_score_adj" % pid, "w", encoding="ascii") as handle:
                handle.write(OOM_SCORE)
        except OSError:
            pass                     # the run is over already, or this is no Linux
        threading.Thread(target=self._listen, args=(self._child.stderr,), name="vlc-err",
                         daemon=True).start()

    def _listen(self, stream):
        try:
            while stream.read1(65536):
                pass
        except (OSError, ValueError):
            pass

    def first_line(self, most, seconds):
        """The first line the run writes to its standard output (without
        its end), waiting at most `seconds` for it and reading at most
        `most` bytes; b"" when none came. Needs capture."""
        found = []
        done = threading.Event()

        def read():
            held = b""
            try:
                while len(held) < most and b"\n" not in held:
                    data = self._child.stdout.read1(65536)
                    if not data:
                        break
                    held += data
            except (OSError, ValueError):
                pass
            found.append(held.split(b"\n", 1)[0][:most])
            done.set()
        threading.Thread(target=read, name="vlc-out", daemon=True).start()
        done.wait(seconds)
        return found[0] if found else b""

    def running(self):
        return self._child is not None and self._child.poll() is None

    def code(self):
        """How the run ended, or None while it runs."""
        return None if self._child is None else self._child.poll()

    def freeze(self):
        with self._lock:
            if self.running() and not self._frozen:
                self._signal(signal.SIGSTOP)
                self._frozen = True

    def thaw(self):
        with self._lock:
            if self._frozen:
                self._signal(signal.SIGCONT)
                self._frozen = False

    @property
    def frozen(self):
        return self._frozen

    def _signal(self, number):
        try:
            self._child.send_signal(number)
        except (OSError, ValueError):
            pass

    def wait(self, seconds=None):
        """Wait for the run's end; True when it ended."""
        if self._child is None:
            return True
        try:
            self._child.wait(seconds)
        except subprocess.TimeoutExpired:
            return False
        return True

    def kill(self):
        if self._child is None:
            return
        if self._child.poll() is None:
            self._child.kill()       # SIGKILL ends a frozen run too
        self.wait(5)
        for stream in (self._child.stdout, self._child.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
