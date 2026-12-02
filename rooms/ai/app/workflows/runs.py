# rooms/ai/app/workflows/runs.py — one workflow run at a time, in the
# background: `python3 pipeline.py --job <Group/Job> <command>`
# (all, status or build) in the workflow's folder, as its own process group,
# its output written to a new file in the job's logs/. Stop sends SIGTERM
# to the group and SIGKILL ten seconds later. A run survives a browser
# reload (the server holds it) but not a room restart; the framework stores
# every unit's answer as it comes, so starting the same run again continues
# where it stopped. Pipelines run in the child environment of
# core/claudeenv.py with the PDF helper's folder on PYTHONPATH.

import os
import signal
import subprocess
import sys
import threading
import time

from core import claudeenv

COMMANDS = ("all", "status", "build")
STOP_GRACE = 10.0
TAIL_BYTES = 16 * 1024


class Busy(Exception):
    """A run is going already."""


def utc_text(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


class Runs:
    def __init__(self, layout, python=None):
        self.layout = layout
        self.python = python or sys.executable
        self._lock = threading.Lock()
        self._proc = None
        self._info = {"state": "idle"}
        self._log = None

    def env(self):
        return claudeenv.child_env(self.layout, extra={
            "PYTHONPATH": self.layout.pylib, "PYTHONUNBUFFERED": "1"})

    def start(self, workflow_id, workflow_dir, job, job_dir, command):
        if command not in COMMANDS:
            raise ValueError(command)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                raise Busy()
            logs = os.path.join(job_dir, "logs")
            os.makedirs(logs, mode=0o700, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
            log_path = os.path.join(logs, "run-%s-%s.log" % (stamp, command))
            handle = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                             | os.O_NOFOLLOW, 0o600)
            argv = [self.python, "-B", "pipeline.py", "--job", job, command]
            try:
                proc = subprocess.Popen(argv, cwd=workflow_dir, stdout=handle,
                                        stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL,
                                        start_new_session=True, env=self.env())
            finally:
                os.close(handle)
            self._proc = proc
            self._log = log_path
            self._info = {"state": "running", "workflow": workflow_id,
                          "job": job, "command": command,
                          "started": utc_text(time.time()), "finished": None,
                          "exit": None, "log": os.path.basename(log_path),
                          "stopping": False}
        threading.Thread(target=self._watch, args=(proc,), daemon=True,
                         name="ai-run").start()
        print("ai: run started command=%s" % command, flush=True)
        return self.status()

    def _watch(self, proc):
        code = proc.wait()
        with self._lock:
            if self._proc is not proc:
                return
            stopped = self._info.get("stopping")
            self._info.update(state="stopped" if stopped else
                              ("finished" if code == 0 else "failed"),
                              exit=code, finished=utc_text(time.time()))
        print("ai: run ended exit=%s" % code, flush=True)

    def stop(self, grace=STOP_GRACE):
        """SIGTERM to the run's group, SIGKILL after `grace`; False when no
        run is going."""
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                return False
            self._info["stopping"] = True
        self._signal(proc, signal.SIGTERM)

        def later():
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                self._signal(proc, signal.SIGKILL)

        threading.Thread(target=later, daemon=True, name="ai-run-stop").start()
        return True

    @staticmethod
    def _signal(proc, number):
        try:
            os.killpg(proc.pid, number)
        except (ProcessLookupError, PermissionError):
            pass

    def running(self):
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def status(self):
        with self._lock:
            return dict(self._info)

    def tail(self, limit=TAIL_BYTES):
        """The end of the current run's log as text ('' without one)."""
        with self._lock:
            path = self._log
        if not path:
            return ""
        try:
            with open(path, "rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - limit))
                data = handle.read(limit)
        except OSError:
            return ""
        text = data.decode("utf-8", errors="replace")
        if size > limit and "\n" in text:
            text = text.split("\n", 1)[1]
        return text

    def stop_all(self):
        self.stop(grace=1.0)
