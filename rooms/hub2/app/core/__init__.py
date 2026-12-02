# rooms/hub2/app/core/__init__.py — the core feature: the login and
# sessions, the Settings page with every feature's fold, the export, the
# health check, the shell's base stylesheet and script. Its tables are
# meta, sessions and settings (core/migrate.py).

from core import coreroutes, feature, migrate

FEATURE = feature.Feature(
    name="core",
    title="General",
    migrations=migrate.CORE,
    routes=coreroutes.table,
    menu=("Settings", "/hub/settings"),
    styles=["core/style.css"],
    scripts=["core/hub.js"],
)
