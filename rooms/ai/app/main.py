# rooms/ai/app/main.py — the AI room's start: the environment, the App that
# every request sees, the start-up steps, the background threads and the
# server on 0.0.0.0:8087 (in the tunnel's namespace; Caddy passes /ai/...
# through). Among the start-up steps: the commands `hub`, `hub-pdf`, `butler`
# and `scratchpad` written into /data/bin, and the rules that let Claude Code
# run `butler` and `scratchpad` unasked kept in
# /data/work/.claude/settings.json (link/commands); and the butler told
# that every terminal of the room has ended, as it is told for each one
# that ends later (link/butlerkey: the user's code holds for one session).
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: AI_DATA (required), AI_PASSWORD and AI_API_KEY
# (required: the room refuses to start when one is empty), the pins AI_CLAUDE_VERSION, AI_CLAUDE_URL,
# AI_CLAUDE_SHA256, AI_PYMUPDF_URL, AI_PYMUPDF_SHA256, TZ, and AI_LINK (the
# link directory, /link: when it names an existing directory, the hub's door
# opens there as the unix socket ai.sock, served in its own thread; without
# it the room runs alone), and AI_JOBS (the jobs door's directory, /jobs:
# when it names an existing directory, the unix socket jobs.sock opens there,
# on which only the three calls of the job API are found; a room that needs
# one Claude call, as the World room does, mounts the directory read-only).
# The two secrets are then removed from the process
# environment, so no process the room starts inherits them, and never reach
# a log. There is no request log: the log holds counts and error classes
# only.

import os
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.dirname(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from core import auth as authmod
from core import claudeenv, codehash, coreroutes, settingspage, web
from core import db as dbmod
from fetch import installs
from link import butlerkey, commands
from runner import jobs
from runner import routes as jobroutes
from scratchpad import routes as padroutes
from terminal import linkroutes
from terminal import routes as termroutes
from terminal import sessions
from workflows import catalog, runs
from workflows import routes as wfroutes

PORT = 8087
SWEEP_SECONDS = 3600
TICK_SECONDS = 60
SECRETS = ("AI_PASSWORD", "AI_API_KEY")
LINK_SOCKET = "ai.sock"
JOBS_SOCKET = "jobs.sock"


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    REQUIRED = ("AI_DATA", "AI_PASSWORD", "AI_API_KEY")

    def __init__(self, data_dir, password, api_key,
                 claude_version="", claude_url="", claude_sha256="",
                 pymupdf_url="", pymupdf_sha256="", tz=""):
        self.data_dir = data_dir
        self.password = password
        self.api_key = api_key
        self.claude_version = claude_version
        self.claude_url = claude_url
        self.claude_sha256 = claude_sha256
        self.pymupdf_url = pymupdf_url
        self.pymupdf_sha256 = pymupdf_sha256
        self.tz = tz

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        for name in cls.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        return cls(env["AI_DATA"], env["AI_PASSWORD"], env["AI_API_KEY"],
                   claude_version=env.get("AI_CLAUDE_VERSION", "").strip(),
                   claude_url=env.get("AI_CLAUDE_URL", "").strip(),
                   claude_sha256=env.get("AI_CLAUDE_SHA256", "").strip().lower(),
                   pymupdf_url=env.get("AI_PYMUPDF_URL", "").strip(),
                   pymupdf_sha256=env.get("AI_PYMUPDF_SHA256", "").strip().lower(),
                   tz=env.get("TZ", ""))


class App:
    """Everything a request needs."""

    def __init__(self, settings, app_dir=APP_DIR,
                 www_dir=os.path.join(ROOM_DIR, "www"),
                 framework_dir=os.path.join(ROOM_DIR, "framework"),
                 shell=("bash", "-l"), tell_butler=None):
        self.settings = settings
        # tell_butler(mark): a terminal has ended (None: every one). The
        # real start passes link/butlerkey.later; without it nobody is told,
        # so a room started for a test never reaches the butler.
        self.tell_butler = tell_butler
        self.app_dir = app_dir
        self.www_dir = www_dir
        self.framework_dir = framework_dir
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.layout = claudeenv.Layout(settings.data_dir)
        self.layout.make()
        self.db = dbmod.Database(os.path.join(settings.data_dir, "ai.db"))
        self.auth = authmod.Auth(self.db, settings.password, settings.api_key)
        self.claude = installs.ClaudeCode(self.layout, settings.claude_version,
                                          settings.claude_url, settings.claude_sha256)
        self.pdf = installs.PdfHelper(self.layout, settings.pymupdf_url,
                                      settings.pymupdf_sha256)
        self.queue = jobs.Queue(jobs.run_job(self),
                                limit=lambda: int(self.db.setting("jobs_at_a_time")))
        self.terminals = sessions.Sessions(self.layout, argv=shell,
                                           on_end=self.terminal_ended)
        self.catalog = catalog.Catalog(self.layout.work)
        self.runs = runs.Runs(self.layout)
        self.code = codehash.code_hash(app_dir, www_dir, framework_dir)
        self.link_dir = None              # set by start_link()
        self.routes = []
        for module in (coreroutes, jobroutes, settingspage, termroutes,
                       linkroutes, wfroutes, padroutes):
            self.routes.extend(module.routes(self))
        self.threads = []

    def status(self):
        """GET /ai/api/status."""
        return {
            "claude": self.claude.status(),
            "login": self.layout.logged_in(),
            "pymupdf": self.pdf.status(),
            "runs": self.runs.status(),
            "queue": self.queue.counts(),
            "terminals": len(self.terminals.list()),
            "settings": {name: self.db.setting(name) for name in dbmod.SETTINGS},
        }

    def terminal_ended(self, session):
        """A terminal is gone: the user's code that was given in it must
        not outlive it (link/butlerkey.py)."""
        if self.tell_butler is not None:
            self.tell_butler(session.mark)

    def start_up(self):
        """The start's steps (the framework copied in, the commands written,
        their allow rules kept in work/.claude); returns what each did."""
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()
        for name in os.listdir(self.layout.downloads):
            if name.endswith(".part"):
                try:
                    os.remove(os.path.join(self.layout.downloads, name))
                except OSError as error:
                    web.log_error_class(error)
        copied = catalog.refresh_framework(self.framework_dir, self.layout.work)
        written = commands.write_commands(self.layout, self.app_dir)
        rules = commands.allow_rules(self.layout.work)
        self.claude.check_existing()
        if self.tell_butler is not None:
            self.tell_butler(None)      # no terminal of an earlier start is left
        return {"framework": copied, "commands": written, "rules": rules}

    def start_line(self):
        return "ai: started code=%s claude=%s login=%s" % (
            self.code[:12], "verified" if self.claude.verified() else "absent",
            {True: "yes", False: "no", None: "unknown"}[self.layout.logged_in()])

    def sweep_once(self):
        """The hourly sweep: old sessions, old finished jobs; each step on
        its own, so one that fails skips no other."""
        for step in (self.auth.prune, self.queue.sweep):
            try:
                step()
            except Exception as error:
                web.log_error_class(error)

    def tick_once(self):
        for step in (self.queue.sweep, self.db.retry_checkpoint):
            try:
                step()
            except Exception as error:
                web.log_error_class(error)

    def close(self):
        self.queue.stop()
        self.terminals.end_all()
        self.runs.stop_all()
        self.db.close()


def forget_secrets(environ=None):
    """Remove the room's two secrets from the process environment, so no
    process the room starts inherits them."""
    environ = os.environ if environ is None else environ
    for name in SECRETS:
        environ.pop(name, None)


def _loop(period, step, sleep=time.sleep):
    while True:
        sleep(period)
        try:
            step()
        except Exception as error:
            web.log_error_class(error)


def start_threads(app):
    app.queue.start()
    for period, step, name in ((SWEEP_SECONDS, app.sweep_once, "ai-sweep"),
                               (TICK_SECONDS, app.tick_once, "ai-tick")):
        thread = threading.Thread(target=_loop, args=(period, step), name=name,
                                  daemon=True)
        thread.start()
        app.threads.append(thread)


def start_link(app, directory):
    """The hub's door: the trusted server on <directory>/ai.sock in a
    daemon thread. None (and one line in the log) when the directory is
    missing or a link, or the socket cannot be made; the room runs on."""
    if not directory:
        print("ai: no link", flush=True)
        return None
    if os.path.islink(directory) or not os.path.isdir(directory):
        print("ai: no link (the directory is missing or a link)", flush=True)
        return None
    try:
        server = web.make_unix_server(app, os.path.join(directory, LINK_SOCKET))
    except (OSError, web.LinkRefused) as error:
        print("ai: no link (error %s)" % type(error).__name__, flush=True)
        return None
    app.link_dir = directory
    thread = threading.Thread(target=server.serve_forever, name="ai-link", daemon=True)
    thread.start()
    app.threads.append(thread)
    print("ai: link open", flush=True)
    return server


def start_jobs_door(app, directory):
    """The jobs door: the job API alone (post a job, ask after it, cancel
    it) on <directory>/jobs.sock in a daemon thread, for a room on the plain
    network that needs a Claude call and gets no key. A request there
    counts as one with the key, for those three rows only: no terminal, no
    workflow, no setting and no status is found on this socket. None (and
    one line in the log) when the directory is missing or a link, or the
    socket cannot be made; the room runs on."""
    if not directory:
        return None
    if os.path.islink(directory) or not os.path.isdir(directory):
        print("ai: no jobs door (the directory is missing or a link)", flush=True)
        return None
    try:
        server = web.make_unix_server(app, os.path.join(directory, JOBS_SOCKET),
                                      routes=jobroutes.routes(app))
    except (OSError, web.LinkRefused) as error:
        print("ai: no jobs door (error %s)" % type(error).__name__, flush=True)
        return None
    thread = threading.Thread(target=server.serve_forever, name="ai-jobs-door", daemon=True)
    thread.start()
    app.threads.append(thread)
    print("ai: jobs door open", flush=True)
    return server


def main(env=None):
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(env)
    except ConfigError as error:
        print("ai: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    forget_secrets()
    app = App(settings, tell_butler=butlerkey.later)
    app.start_up()
    print(app.start_line(), flush=True)
    start_threads(app)
    start_link(app, (os.environ if env is None else env).get("AI_LINK", ""))
    start_jobs_door(app, (os.environ if env is None else env).get("AI_JOBS", ""))
    server = web.make_server(app, "0.0.0.0", PORT)
    print("ai: listening on port %d" % server.server_address[1], flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
