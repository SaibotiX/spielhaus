# rooms/ai/app/core/codehash.py — the AI room's code hash: init.sh computes
# the same value on the host and /ai/ping reports it, so a check can prove
# that the running room runs the checkout's code.
#
# The hash is SHA-256 over the text `sha256sum` prints for every regular
# file under the code directories, with the paths written as `app/...`,
# `www/...` and `framework/...`, the lines sorted by code point. On the host
# the same value is
#   cd rooms/ai && find app www framework -type f ! -path '*/__pycache__/*' \
#     ! -name '*.pyc' -print0 | xargs -0 sha256sum | LC_ALL=C sort \
#     | sha256sum | cut -d' ' -f1
# Byte-compiled files are skipped (the container runs with -B and never
# writes them; a local run may). Symbolic links are not regular files
# and are skipped, as `find -type f` skips them.

import hashlib
import os
import stat

CHUNK = 65536


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _skipped(relative):
    parts = relative.split("/")
    return "__pycache__" in parts or relative.endswith(".pyc")


def listing(directories):
    """The sorted `sha256sum` lines for `directories`, a list of
    (label, path) pairs such as [("app", "/app"), ("www", "/www")]."""
    lines = []
    for label, root in directories:
        for current, dirs, files in os.walk(root):
            dirs.sort()
            for name in files:
                full = os.path.join(current, name)
                if not stat.S_ISREG(os.lstat(full).st_mode):
                    continue
                relative = os.path.relpath(full, root).replace(os.sep, "/")
                if _skipped(relative):
                    continue
                lines.append("%s  %s/%s\n" % (file_sha256(full), label,
                                               relative))
    return sorted(lines)


def code_hash(app_dir, www_dir, framework_dir):
    """The code hash over the application, page and framework directories."""
    text = "".join(listing([("app", app_dir), ("www", www_dir),
                            ("framework", framework_dir)]))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
