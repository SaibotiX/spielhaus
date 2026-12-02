# rooms/ai/app/fetch/unpack.py — unpacking a verified archive with every
# member checked first. A member is refused (and nothing is unpacked) when
# its name is absolute, holds `..`, a backslash or a NUL, is empty, or when
# it is anything but a regular file or a directory (a link, a device, a
# FIFO). Written files are created with O_EXCL and O_NOFOLLOW inside a
# directory the caller made fresh, so no member can land outside it; the
# total size is capped while the bytes are copied, not only by the sizes
# the archive claims.

import os
import stat
import tarfile
import zipfile

CHUNK = 1024 * 1024


class UnsafeArchive(Exception):
    """The archive holds a member that is not allowed, or is too large."""


def check_name(name):
    """The member name as a list of parts; UnsafeArchive when it is not a
    plain relative path."""
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise UnsafeArchive("bad name")
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise UnsafeArchive("absolute name")
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise UnsafeArchive("bad name")
    return parts


def _copy(source, target_path, mode, budget):
    """Copy the file object `source` into a new file; returns the bytes
    written; UnsafeArchive when the copy exceeds `budget`."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    handle = os.open(target_path, flags, mode)
    written = 0
    with os.fdopen(handle, "wb") as out:
        while True:
            block = source.read(CHUNK)
            if not block:
                break
            written += len(block)
            if written > budget:
                raise UnsafeArchive("too large")
            out.write(block)
    return written


def _inside(root, parts):
    target = os.path.join(root, *parts)
    real_root = os.path.realpath(root)
    real = os.path.realpath(os.path.dirname(target))
    if real != real_root and not real.startswith(real_root + os.sep):
        raise UnsafeArchive("outside")
    return target


def tgz_member(archive, wanted, target_path, max_bytes, mode=0o755):
    """Check every member of the .tgz `archive`, then write the regular
    file member `wanted` (e.g. "package/claude") to `target_path`."""
    found = None
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = check_name(member.name)
            if not (member.isreg() or member.isdir()):
                raise UnsafeArchive("not a file")
            if member.isreg() and "/".join(parts) == wanted:
                found = member
        if found is None:
            raise UnsafeArchive("missing")
        if found.size > max_bytes:
            raise UnsafeArchive("too large")
        source = tar.extractfile(found)
        if source is None:
            raise UnsafeArchive("not a file")
        with source:
            return _copy(source, target_path, mode, max_bytes)


def _zip_kind(info):
    """'dir', 'file', or None for a link, device or FIFO."""
    kind = stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)
    if info.filename.endswith("/"):
        return "dir" if kind in (0, stat.S_IFDIR) else None
    if kind in (0, stat.S_IFREG):
        return "file"
    return None


def wheel_into(archive, target_dir, max_bytes, max_files):
    """Check every member of the wheel (a zip) `archive`, then write all of
    them into the empty directory `target_dir`; returns the file count."""
    with zipfile.ZipFile(archive) as wheel:
        infos = wheel.infolist()
        if len(infos) > max_files:
            raise UnsafeArchive("too many")
        plan = []
        claimed = 0
        for info in infos:
            parts = check_name(info.filename)
            kind = _zip_kind(info)
            if kind is None:
                raise UnsafeArchive("not a file")
            claimed += info.file_size
            plan.append((info, parts, kind))
        if claimed > max_bytes:
            raise UnsafeArchive("too large")
        budget = max_bytes
        count = 0
        for info, parts, kind in plan:
            if kind == "dir":
                os.makedirs(os.path.join(target_dir, *parts), mode=0o755,
                            exist_ok=True)
                _inside(target_dir, parts + ["x"])
                continue
            parent = os.path.join(target_dir, *parts[:-1])
            os.makedirs(parent, mode=0o755, exist_ok=True)
            target = _inside(target_dir, parts)
            with wheel.open(info) as source:
                budget -= _copy(source, target, 0o644, budget)
            count += 1
        return count
