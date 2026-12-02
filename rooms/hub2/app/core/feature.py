# rooms/hub2/app/core/feature.py — the feature contract and its loader.
#
# Every package under app/ that is a feature defines in its __init__.py
#   FEATURE = core.feature.Feature(name="cal", ...)
# and app/features.py lists the packages in their order (core first).
# The App migrates, starts and routes the features in that order; the
# shell links their stylesheets and scripts in that order and builds the
# menu from their `menu` entries (core's Settings last). A feature imports
# core freely and another feature only for a call it needs (dump and ai
# call into files and cal, ai into pemacs too). The loader imports nothing by name at run time: app/features.py
# imports the packages itself, so the loader only picks from its list.

import dataclasses
import re
from typing import Any, Callable

_NAME_RE = re.compile(r"[a-z][a-z0-9]{0,19}")
_ASSET_RE = re.compile(r"[a-z][a-z0-9_-]{0,19}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,80}"
                       r"\.(css|js)")


def _no_routes():
    return []


@dataclasses.dataclass
class Feature:
    """One feature of the hub.

    name            "cal": the package name; settings keys and the schema
                    version ("schema:<name>") are namespaced by it
    migrations      its forward-only schema steps: callables(tx), or
                    core.migrate.Step(apply, foreign_keys_off=True)
    routes          callable returning its list of core.routing.Route
    settings        its core.settings.Definition rows (bound to `name`)
    menu            (label, href) for the main menu, or None
    styles, scripts www paths ("cal/week.css") linked on every page
    start           callable(app) run once at start, after migrations
                    (seed rows, app.scheduler.register(name, job))
    export          callable(db) -> {table name: [row dicts]} for
                    GET /hub/api/export.json
    title           the heading of its fold on /hub/settings
    settings_links  [(label, href)] shown in its fold (its own sub-pages)
    static          callable(req, rel) -> web.Response or None, asked
                    before the default static handler for every
                    /hub/<rel> that passed the static safety rules
    """

    name: str
    migrations: list = dataclasses.field(default_factory=list)
    routes: Callable[[], list] = _no_routes
    settings: list = dataclasses.field(default_factory=list)
    menu: Any = None
    styles: list = dataclasses.field(default_factory=list)
    scripts: list = dataclasses.field(default_factory=list)
    start: Any = None
    export: Any = None
    title: Any = None
    settings_links: list = dataclasses.field(default_factory=list)
    static: Any = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not _NAME_RE.fullmatch(self.name):
            raise ValueError("bad feature name %r" % (self.name,))
        if self.title is None:
            self.title = self.name.capitalize()
        self.migrations = list(self.migrations)
        self.settings = list(self.settings)
        self.styles = list(self.styles)
        self.scripts = list(self.scripts)
        self.settings_links = [tuple(link) for link in self.settings_links]
        for path in self.styles + self.scripts:
            if not _ASSET_RE.fullmatch(path):
                raise ValueError("bad asset path %r of %s" % (path, self.name))
        if self.menu is not None:
            self.menu = tuple(self.menu)
            if len(self.menu) != 2 or not self.menu[1].startswith("/hub/"):
                raise ValueError("bad menu entry of %s" % self.name)
        keys = set()
        for definition in self.settings:
            definition.bind(self.name)
            if definition.key in keys:
                raise ValueError("settings key %s of %s named twice"
                                 % (definition.key, self.name))
            keys.add(definition.key)
        for _label, href in self.settings_links:
            if not href.startswith("/hub/"):
                raise ValueError("bad settings link of %s" % self.name)


def all_features():
    """The features app/features.py lists, in order."""
    import features
    return list(features.FEATURES)


def load():
    """The features to run, core first: all of app/features.py. Names
    must be unique."""
    chosen = all_features()
    names = [f.name for f in chosen]
    if names[0] != "core":
        raise ValueError("the first feature must be core")
    if len(set(names)) != len(names):
        raise ValueError("a feature is named twice")
    return chosen
