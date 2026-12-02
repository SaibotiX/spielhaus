# rooms/ai/app/fetch/installs.py — the two pinned installs and their state.
#
# ClaudeCode: the npm package of AI_CLAUDE_VERSION (only the address
# https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/-/
# claude-code-linux-x64-<version>.tgz passes), fetched into downloads/, its
# SHA-256 compared with AI_CLAUDE_SHA256, then `package/claude` written to
# bin/claude (mode 755). PdfHelper: the pinned PyMuPDF wheel from
# files.pythonhosted.org, unpacked into pylib/ (swapped in whole).
# Each install keeps a stamp (bin/claude.json, pylib.json) with the pin it
# was made from; it counts as verified only while the stamp names today's
# pin, so a bumped pin makes the room fetch again. At start the Claude
# binary is hashed once in a thread and compared with the stamp: a binary
# changed since its install is not used. One fetch runs at a time per
# install, in a daemon thread; the log holds the state and the byte count,
# never the address.

import json
import os
import re
import shutil
import stat
import threading

from fetch import pinned, unpack

CLAUDE_URL = ("https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/"
              "-/claude-code-linux-x64-%s.tgz")
VERSION_RE = re.compile(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,6}")
SHA_RE = re.compile(r"[0-9a-f]{64}")
WHEEL_RE = re.compile(r"https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/"
                      r"[0-9a-f]{2}/[0-9a-f]{60}/pymupdf-[0-9][0-9.]{0,15}-"
                      r"cp3[0-9]{1,2}-abi3-manylinux_[0-9_]{1,12}_x86_64\.whl")
MISMATCH = "The downloaded file's SHA-256 differs from the pin."
UNSAFE = "The archive holds a path that is not allowed; nothing was unpacked."
TOO_LARGE = "The download is larger than allowed and was stopped."
NOT_PINNED = "No pin is set for this download."


def log(line):
    print(line, flush=True)


def read_stamp(path):
    """The stamp's JSON object, or {} when it is missing or not a regular
    file."""
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            return {}
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_stamp(path, value):
    tmp = path + ".tmp"
    pinned.remove(tmp)
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(value, out, sort_keys=True)
    os.replace(tmp, path)


class Install:
    """The shared state machine: idle, fetching, verifying, done, failed."""

    name = "install"
    label = "The file"
    max_download = 0

    def __init__(self, layout, url, sha256):
        self.layout = layout
        self.url = (url or "").strip()
        self.sha256 = (sha256 or "").strip().lower()
        self._lock = threading.Lock()
        self._thread = None
        self._fetch = {"state": "idle", "bytes": 0, "total": 0, "error": ""}

    # -- what subclasses fill in -------------------------------------------------

    def check_url(self, url):
        return False

    def verified(self):
        return False

    def present(self):
        return False

    def install(self, archive, digest):
        raise NotImplementedError

    # -- state ------------------------------------------------------------------

    def pinned(self):
        return bool(self.url) and bool(SHA_RE.fullmatch(self.sha256))

    def part_path(self):
        return os.path.join(self.layout.downloads, self.name + ".part")

    def fetch_state(self):
        with self._lock:
            return dict(self._fetch)

    def _set(self, **fields):
        with self._lock:
            self._fetch.update(fields)

    def fetching(self):
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout=None):
        """Join the running thread (for a test); True when none runs after it."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    def _start(self, target, name):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._thread = threading.Thread(target=target, name=name, daemon=True)
            self._thread.start()
            return True

    def status(self):
        return {"present": self.present(), "verified": self.verified(),
                "pinned": self.pinned(), "fetch": self.fetch_state()}

    # -- the fetch --------------------------------------------------------------

    def fetch(self):
        """Start the one fetch; False while one runs or when verified."""
        if self.fetching():
            return False
        if self.verified():
            self._set(state="done", error="")
            return False
        self._set(state="fetching", bytes=0, total=0, error="")
        return self._start(self._run_fetch, "ai-fetch-" + self.name)

    def _run_fetch(self):
        if not self.pinned() or not self.check_url(self.url):
            self._set(state="failed", error=self.not_pinned_sentence())
            log("ai: fetch %s failed bytes=0" % self.name)
            return
        part = self.part_path()
        count = 0
        try:
            os.makedirs(self.layout.downloads, mode=0o700, exist_ok=True)
            pinned.remove(part)
            digest, count = pinned.download(self.url, part, self._set,
                                            self.max_download)
            if digest != self.sha256:
                self._set(state="failed", error=MISMATCH, bytes=count)
                log("ai: fetch %s failed bytes=%d" % (self.name, count))
                return
            self._set(state="verifying")
            self.install(part, digest)
            self._set(state="done", bytes=count, error="")
            log("ai: fetch %s done bytes=%d" % (self.name, count))
        except unpack.UnsafeArchive:
            self._set(state="failed", error=UNSAFE)
            log("ai: fetch %s failed bytes=%d" % (self.name, count))
        except pinned.TooLarge:
            self._set(state="failed", error=TOO_LARGE)
            log("ai: fetch %s failed bytes=%d" % (self.name, count))
        except Exception as error:  # IncompleteRead and kin
            self._set(state="failed", error="%s could not be fetched (%s)."
                      % (self.label, type(error).__name__))
            log("ai: fetch %s failed bytes=%d" % (self.name, count))
        finally:
            pinned.remove(part)

    def not_pinned_sentence(self):
        return NOT_PINNED


class ClaudeCode(Install):
    name = "claude"
    label = "Claude Code"
    max_download = 400 * 1024 * 1024
    max_binary = 512 * 1024 * 1024

    def __init__(self, layout, version, url, sha256):
        super().__init__(layout, url, sha256)
        self.version = (version or "").strip()
        self.changed = False          # the binary differs from its stamp

    def check_url(self, url):
        return (bool(VERSION_RE.fullmatch(self.version))
                and url == CLAUDE_URL % self.version)

    def not_pinned_sentence(self):
        return ("The Claude Code address is not the pinned npm package of "
                "version %s." % (self.version or "(none)"))

    def stamp_path(self):
        return self.layout.claude + ".json"

    def present(self):
        try:
            info = os.lstat(self.layout.claude)
        except OSError:
            return False
        return stat.S_ISREG(info.st_mode) and info.st_size > 0

    def verified(self):
        if self.changed or not self.present() or not self.pinned():
            return False
        stamp = read_stamp(self.stamp_path())
        try:
            size = os.lstat(self.layout.claude).st_size
        except OSError:
            return False
        return (stamp.get("archive_sha256") == self.sha256
                and stamp.get("version") == self.version
                and stamp.get("size") == size)

    def status(self):
        out = super().status()
        out["version"] = self.version
        return out

    def install(self, archive, digest):
        target = self.layout.claude
        new = target + ".new"
        pinned.remove(new)
        os.makedirs(self.layout.bin, mode=0o700, exist_ok=True)
        try:
            size = unpack.tgz_member(archive, "package/claude", new,
                                     self.max_binary, mode=0o755)
            binary = pinned.file_sha256(new)
            os.chmod(new, 0o755)
            pinned.remove(self.stamp_path())
            os.replace(new, target)
        finally:
            pinned.remove(new)
        write_stamp(self.stamp_path(), {"archive_sha256": digest,
                                        "version": self.version,
                                        "binary_sha256": binary, "size": size})
        self.changed = False

    def check_existing(self):
        """Hash an installed binary once (at start, in a thread) and stop
        using it when it differs from its stamp. True when a check started."""
        if not self.verified() or self.fetching():
            return False
        return self._start(self._run_check, "ai-check-claude")

    def _run_check(self):
        stamp = read_stamp(self.stamp_path())
        try:
            same = pinned.file_sha256(self.layout.claude) == stamp.get("binary_sha256")
        except OSError:
            same = False
        if not same:
            self.changed = True
            self._set(state="failed", error="The installed Claude Code differs "
                      "from the verified one; fetch it again.")
            log("ai: check claude failed")


class PdfHelper(Install):
    name = "pymupdf"
    label = "The PDF helper"
    max_download = 100 * 1024 * 1024
    max_unpacked = 300 * 1024 * 1024
    max_files = 5000

    def check_url(self, url):
        return bool(WHEEL_RE.fullmatch(url))

    def not_pinned_sentence(self):
        if not self.url:
            return "The PDF helper has no pin (AI_PYMUPDF_URL is empty)."
        return "The PDF helper's address is not a pinned PyMuPDF wheel."

    def stamp_path(self):
        return self.layout.pylib + ".json"

    def present(self):
        try:
            return stat.S_ISDIR(os.lstat(self.layout.pylib).st_mode)
        except OSError:
            return False

    def verified(self):
        if not self.present() or not self.pinned():
            return False
        return read_stamp(self.stamp_path()).get("archive_sha256") == self.sha256

    def install(self, archive, digest):
        target = self.layout.pylib
        new, old = target + ".new", target + ".old"
        for path in (new, old):
            shutil.rmtree(path, ignore_errors=True)
        os.makedirs(new, mode=0o700)
        try:
            count = unpack.wheel_into(archive, new, self.max_unpacked,
                                      self.max_files)
            pinned.remove(self.stamp_path())
            if self.present():
                os.replace(target, old)
            os.replace(new, target)
        finally:
            shutil.rmtree(new, ignore_errors=True)
            shutil.rmtree(old, ignore_errors=True)
        write_stamp(self.stamp_path(), {"archive_sha256": digest, "files": count})
