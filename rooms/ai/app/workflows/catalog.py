# rooms/ai/app/workflows/catalog.py — what lives in the work directory and
# how the room reaches it safely.
#
# A workflow is a folder under tasks/ (at any depth, inside collections)
# holding pipeline.py and CLAUDE.md; folders starting with `_` or `.` are
# templates or data and are skipped, as are the data folders (jobs, results,
# output, logs, cache, material, reference). Its description is the
# `> Workflow:` line of its CLAUDE.md. A job is a folder under the
# workflow's jobs/ with job.json or one of input/ results/ output/ logs/
# cache/; any other folder there is a group and is searched (the framework's
# own rule). Claude Code writes in the work directory too, so every path
# the room opens is checked part by part: no link, no `..`, nothing outside
# the work directory. The framework's files are copied from the read-only
# framework/ into the work directory at every start; tasks/ is the user's
# and is never written by that copy. A new workflow is a copy of the
# framework's _template (create_workflow; an existing folder is never
# written into).

import os
import re
import secrets
import stat

SEGMENT_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}")
FILE_RE = re.compile(r"[^/\\\x00-\x1f\x7f]{1,200}")
JOB_DIRS = ("input", "results", "output", "logs", "cache")
DATA_DIRS = set(JOB_DIRS) | {"jobs", "material", "reference"}
BROWSABLE = ("input", "output", "logs")
MAX_DEPTH = 5
MAX_LIST = 500
COPY_CHUNK = 1024 * 1024


class BadPath(Exception):
    """A name or path the room does not open."""


class Exists(Exception):
    """A folder of that name is there already."""


def _is_dir(path):
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _is_file(path):
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def segments(text, pattern=SEGMENT_RE):
    """`A/B/C` as checked parts; BadPath for anything else."""
    if not isinstance(text, str) or not text or len(text) > 400:
        raise BadPath(text)
    parts = text.strip("/").split("/")
    for part in parts:
        if part in (".", "..") or not pattern.fullmatch(part):
            raise BadPath(text)
    return parts


def walk_to(root, parts, last_file=False):
    """root/parts... after checking that every part below root exists as a
    directory and is not a link (the last one a regular file when
    `last_file`); BadPath otherwise."""
    path = root
    for index, part in enumerate(parts):
        path = os.path.join(path, part)
        want_file = last_file and index == len(parts) - 1
        if not (_is_file(path) if want_file else _is_dir(path)):
            raise BadPath(part)
    return path


def make_dirs(root, parts):
    """Create root/parts... part by part, refusing a link on the way."""
    path = root
    for part in parts:
        path = os.path.join(path, part)
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            if not _is_dir(path):
                raise BadPath(part)
    return path


class Catalog:
    def __init__(self, work_dir):
        self.work = work_dir
        self.tasks = os.path.join(work_dir, "tasks")

    # -- workflows --------------------------------------------------------------------

    def workflows(self):
        """[{id, description, jobs}] sorted by id."""
        found = []
        self._scan(self.tasks, [], found)
        return sorted(found, key=lambda item: item["id"].lower())

    def _scan(self, path, parts, found):
        if len(parts) > MAX_DEPTH or len(found) >= MAX_LIST:
            return
        try:
            names = sorted(os.listdir(path))
        except OSError:
            return
        if parts and _is_file(os.path.join(path, "pipeline.py")) \
                and _is_file(os.path.join(path, "CLAUDE.md")):
            found.append({"id": "/".join(parts),
                          "description": self.description(path),
                          "jobs": self.jobs_in(path)})
            return
        for name in names:
            if name.startswith(("_", ".")) or name in DATA_DIRS:
                continue
            child = os.path.join(path, name)
            if SEGMENT_RE.fullmatch(name) and _is_dir(child):
                self._scan(child, parts + [name], found)

    @staticmethod
    def description(path):
        try:
            with open(os.path.join(path, "CLAUDE.md"), "r", encoding="utf-8",
                      errors="replace") as handle:
                text = handle.read(65536)
        except OSError:
            return ""
        for line in text.splitlines():
            if line.startswith("> Workflow:"):
                return line[len("> Workflow:"):].strip()[:300]
        return ""

    def workflow_dir(self, workflow_id):
        parts = segments(workflow_id)
        if any(part.startswith("_") or part in DATA_DIRS for part in parts):
            raise BadPath(workflow_id)
        path = walk_to(self.tasks, parts)
        if not (_is_file(os.path.join(path, "pipeline.py"))
                and _is_file(os.path.join(path, "CLAUDE.md"))):
            raise BadPath(workflow_id)
        return path

    def create_workflow(self, workflow_id, template_dir):
        """tasks/<id>/ as a copy of `template_dir` (the framework's own
        _template, read-only); BadPath for a name the catalog would not list
        (or one inside another workflow), Exists when the folder is there.
        Returns the workflow's id."""
        parts = segments(workflow_id)
        if len(parts) > MAX_DEPTH or any(
                part.startswith("_") or part in DATA_DIRS for part in parts):
            raise BadPath(workflow_id)
        path = self.tasks
        for part in parts[:-1]:
            path = os.path.join(path, part)
            if os.path.lexists(path) and (not _is_dir(path) or (
                    _is_file(os.path.join(path, "pipeline.py"))
                    and _is_file(os.path.join(path, "CLAUDE.md")))):
                raise BadPath(workflow_id)
        parent = make_dirs(self.tasks, parts[:-1])
        target = os.path.join(parent, parts[-1])
        try:
            os.mkdir(target, 0o700)
        except FileExistsError:
            raise Exists(workflow_id)
        copy_tree(template_dir, target)
        return "/".join(parts)

    # -- jobs -------------------------------------------------------------------------

    @staticmethod
    def _is_job(path):
        return _is_file(os.path.join(path, "job.json")) or any(
            _is_dir(os.path.join(path, name)) for name in JOB_DIRS)

    def jobs_in(self, workflow_path):
        out = []
        self._jobs(os.path.join(workflow_path, "jobs"), [], out)
        return out

    def _jobs(self, path, parts, out):
        if len(parts) > 3 or len(out) >= MAX_LIST:
            return
        try:
            names = sorted(os.listdir(path))
        except OSError:
            return
        for name in names:
            child = os.path.join(path, name)
            if name.startswith(".") or not SEGMENT_RE.fullmatch(name) or not _is_dir(child):
                continue
            if self._is_job(child):
                out.append("/".join(parts + [name]))
            else:
                self._jobs(child, parts + [name], out)

    def job_dir(self, workflow_id, job):
        jobs = os.path.join(self.workflow_dir(workflow_id), "jobs")
        if not _is_dir(jobs):
            raise BadPath(job)
        path = walk_to(jobs, segments(job))
        if not self._is_job(path):
            raise BadPath(job)
        return path

    def create_job(self, workflow_id, job):
        """jobs/<Group>/<Job>/ with its five folders; the job's path. A
        group that is itself a job (as the template's `example`) is
        refused: a job inside a job would never be listed."""
        parts = segments(job)
        if len(parts) != 2:
            raise BadPath(job)
        workflow = self.workflow_dir(workflow_id)
        if self._is_job(os.path.join(workflow, "jobs", parts[0])):
            raise BadPath(job)               # the group is a job itself
        path = make_dirs(workflow, ["jobs"] + parts)
        for name in JOB_DIRS:
            make_dirs(path, [name])
        return path

    # -- files ------------------------------------------------------------------------

    def files(self, job_path, folder):
        """[{path, size}] of the regular files under the job's `folder`."""
        if folder not in BROWSABLE:
            raise BadPath(folder)
        root = os.path.join(job_path, folder)
        out = []
        if not _is_dir(root):
            return out
        for current, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                             and _is_dir(os.path.join(current, d)))
            for name in sorted(names):
                full = os.path.join(current, name)
                if name.startswith(".") or not _is_file(full):
                    continue
                out.append({"path": os.path.relpath(full, job_path).replace(os.sep, "/"),
                            "size": os.lstat(full).st_size})
                if len(out) >= MAX_LIST:
                    return out
        return out

    def file_path(self, job_path, relative):
        """A regular file under input/, output/ or logs/ of the job."""
        parts = segments(relative, FILE_RE)
        if len(parts) < 2 or parts[0] not in BROWSABLE:
            raise BadPath(relative)
        return walk_to(job_path, parts, last_file=True)

    def store(self, job_path, name, chunks):
        """Write an upload to input/<name> (replacing a file of that name);
        returns the bytes written."""
        segments(name, FILE_RE)
        if name.startswith(".") or "/" in name:
            raise BadPath(name)
        folder = make_dirs(job_path, ["input"])
        target = os.path.join(folder, name)
        if os.path.lexists(target) and not _is_file(target):
            raise BadPath(name)
        tmp = os.path.join(folder, ".upload-%s.part" % secrets.token_hex(6))
        try:
            os.remove(tmp)
        except OSError:
            pass
        written = 0
        handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600)
        try:
            with os.fdopen(handle, "wb") as out:
                for chunk in chunks:
                    out.write(chunk)
                    written += len(chunk)
            os.replace(tmp, target)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return written


def copy_file(source, target):
    """One regular file copied to a new `target` (never through a link)."""
    with open(source, "rb") as src:
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | os.O_NOFOLLOW, 0o600)
        with os.fdopen(handle, "wb") as out:
            while True:
                block = src.read(COPY_CHUNK)
                if not block:
                    break
                out.write(block)


def copy_tree(source_dir, target_dir):
    """Every regular file under `source_dir` into the empty `target_dir`
    (no __pycache__, no .pyc, no links)."""
    for current, dirs, names in os.walk(source_dir):
        relative = os.path.relpath(current, source_dir)
        parts = [] if relative == "." else relative.split(os.sep)
        dirs[:] = sorted(d for d in dirs if d != "__pycache__"
                         and _is_dir(os.path.join(current, d)))
        folder = make_dirs(target_dir, parts)
        for name in sorted(names):
            source = os.path.join(current, name)
            if not name.endswith(".pyc") and _is_file(source):
                copy_file(source, os.path.join(folder, name))


def refresh_framework(framework_dir, work_dir):
    """Copy every regular file of framework/ into the work directory
    (overwriting the framework's own files there; tasks/ is never
    touched); returns the number of files copied."""
    os.makedirs(work_dir, mode=0o700, exist_ok=True)
    make_dirs(work_dir, ["tasks"])
    count = 0
    for current, dirs, names in os.walk(framework_dir):
        relative = os.path.relpath(current, framework_dir)
        parts = [] if relative == "." else relative.split(os.sep)
        if parts[:1] == ["tasks"]:
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        target_dir = make_dirs(work_dir, parts)
        for name in sorted(names):
            source = os.path.join(current, name)
            if name.endswith(".pyc") or not _is_file(source):
                continue
            target = os.path.join(target_dir, name)
            if os.path.lexists(target) and not _is_file(target):
                raise BadPath(name)
            tmp = target + ".new"
            try:
                os.remove(tmp)
            except OSError:
                pass
            with open(source, "rb") as src:
                handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                 | os.O_NOFOLLOW, 0o600)
                with os.fdopen(handle, "wb") as out:
                    while True:
                        block = src.read(COPY_CHUNK)
                        if not block:
                            break
                        out.write(block)
            os.replace(tmp, target)
            count += 1
    return count
