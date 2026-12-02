# rooms/swarm/app/core/codehash.py — the code hash the Swarm room reports on
# /swarm/ping and init.sh records, so that init.sh can restart a room that
# still runs old code (the code is mounted read-only, and `up` alone would
# not load a change). Comparing the two shows whether the running room
# runs the checkout's code.
#
# The hash is SHA-256 over the text `sha256sum` prints for every regular
# file under app/ and www/, the lines sorted by code point. init.sh computes
# the same value on the host with
#   cd rooms/swarm && find app www -type f ! -path '*/__pycache__/*' \
#     ! -name '*.pyc' -print0 | xargs -0 sha256sum | LC_ALL=C sort \
#     | sha256sum | cut -d' ' -f1
# Byte-compiled files are skipped (the container never writes them, a run
# on a local machine may); links are not regular files and are skipped, as
# `find -type f` skips them.

import hashlib
import os
import stat


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def code_hash(app_dir, www_dir):
    """The hash over the application and page folders."""
    lines = []
    for label, root in (("app", app_dir), ("www", www_dir)):
        for current, dirs, names in os.walk(root):
            for name in names:
                full = os.path.join(current, name)
                relative = os.path.relpath(full, root).replace(os.sep, "/")
                if "__pycache__" in relative.split("/") or relative.endswith(".pyc"):
                    continue
                if stat.S_ISREG(os.lstat(full).st_mode):
                    lines.append("%s  %s/%s\n" % (_file_sha256(full), label, relative))
    return hashlib.sha256("".join(sorted(lines)).encode("utf-8")).hexdigest()
