# rooms/butler/app/core/codehash.py — the butler's code hash: init.sh
# computes the same value on the host and GET /ping reports it, so the
# code the running butler runs can be compared with the checkout's.
#
# The hash is SHA-256 over the text `sha256sum` prints for every regular
# file under app/, with the paths written as `app/...`, the lines sorted by
# code point. On the host the same value is
#   cd rooms/butler && find app -type f ! -path '*/__pycache__/*' \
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


def listing(root, label="app"):
    """The sorted `sha256sum` lines for the files under `root`."""
    lines = []
    for current, dirs, files in os.walk(root):
        dirs.sort()
        for name in files:
            full = os.path.join(current, name)
            relative = os.path.relpath(full, root).replace(os.sep, "/")
            # by its name first: a byte-compiled file another run
            # writes at this moment can be gone before it is looked at
            if _skipped(relative) or not stat.S_ISREG(os.lstat(full).st_mode):
                continue
            lines.append("%s  %s/%s\n" % (file_sha256(full), label, relative))
    return sorted(lines)


def code_hash(app_dir):
    return hashlib.sha256("".join(listing(app_dir)).encode("utf-8")).hexdigest()
