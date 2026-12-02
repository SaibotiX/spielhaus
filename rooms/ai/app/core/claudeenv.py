# rooms/ai/app/core/claudeenv.py — where Claude Code lives in the room's
# data directory and the environment every process the room starts runs in
# (the terminal's shell, the runner's `claude -p`, a workflow's pipeline).
#
# Layout under AI_DATA (/data): bin/ (the verified `claude` binary, first on
# PATH), home/ (HOME: Claude Code keeps its login in home/.claude, mode
# 700), tmp/ (TMPDIR: the image's /tmp is noexec), work/ (the workflows'
# work directory), downloads/ (a fetch in progress), pylib/ (the optional
# PDF helper, on PYTHONPATH for pipelines only).
# The child environment is the room's own minus its secrets (AI_PASSWORD,
# AI_API_KEY) and ANTHROPIC_API_KEY (Claude Code would bill a key instead of
# the claude.ai login), plus HOME, TMPDIR, PATH and the two switches that
# stop Claude Code's self-update and its non-essential traffic.

import os
import stat

REMOVED = ("AI_PASSWORD", "AI_API_KEY", "ANTHROPIC_API_KEY", "PYTHONPATH")
SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"
DIRS = ("bin", "home", "tmp", "work", "downloads")
CREDENTIALS = (".claude", ".credentials.json")


class Layout:
    """The paths under the data directory."""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.bin = os.path.join(data_dir, "bin")
        self.home = os.path.join(data_dir, "home")
        self.tmp = os.path.join(data_dir, "tmp")
        self.work = os.path.join(data_dir, "work")
        self.downloads = os.path.join(data_dir, "downloads")
        self.pylib = os.path.join(data_dir, "pylib")
        self.claude = os.path.join(self.bin, "claude")

    def make(self):
        """The directories, mode 700 (the room runs with umask 077)."""
        for name in DIRS:
            os.makedirs(os.path.join(self.data_dir, name), mode=0o700,
                        exist_ok=True)
        os.chmod(self.home, 0o700)

    def ensure_profile(self):
        """home/.bash_profile, written once when missing (never
        overwritten): a login shell reads /etc/profile, which resets PATH,
        so this puts bin/ first again and then reads ~/.bashrc."""
        path = os.path.join(self.home, ".bash_profile")
        if os.path.lexists(path):
            return False
        text = ("# Written once by the AI room (it never changes this file again):\n"
                "# /etc/profile resets PATH, so Claude Code's folder goes first again.\n"
                'case ":$PATH:" in *":%s:"*) ;; *) PATH="%s:$PATH" ;; esac\n'
                "export PATH\n"
                "[ -f ~/.bashrc ] && . ~/.bashrc\n" % (self.bin, self.bin))
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        return True

    def credentials_path(self):
        return os.path.join(self.home, *CREDENTIALS)

    def logged_in(self):
        """True when Claude Code's credentials file exists and is not empty,
        False when it is missing, None when it cannot be looked at. Only
        its existence and size are read, never its content."""
        try:
            info = os.lstat(self.credentials_path())
        except FileNotFoundError:
            return False
        except NotADirectoryError:
            return False
        except OSError:
            return None
        return stat.S_ISREG(info.st_mode) and info.st_size > 0


def child_env(layout, base=None, extra=None):
    """The environment for a process the room starts."""
    base = os.environ if base is None else base
    env = {key: value for key, value in base.items() if key not in REMOVED}
    path = env.get("PATH") or SYSTEM_PATH
    env.update({
        "HOME": layout.home,
        "TMPDIR": layout.tmp,
        "PATH": layout.bin + ":" + path,
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "LANG": env.get("LANG") or "C.UTF-8",
    })
    if extra:
        env.update(extra)
    return env
