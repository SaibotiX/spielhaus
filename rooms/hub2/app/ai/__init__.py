# rooms/hub2/app/ai/__init__.py — the AI link: a terminal in which Claude
# Code runs in the AI room, shown on the hub's AI page (menu "AI", session
# "hub", every op) and in the PDF viewer's AI window (session
# "pdf-<id>", that PDF only). The two rooms talk through two socket files
# in the link directory (HUB_LINK): the hub asks the AI room through
# ai.sock (sessions.py, workflows.py, the Scratchpad page scratchpad.py,
# the WebSocket relay wsproxy.py), and Claude's `hub` command asks the hub
# through hub.sock (core/linkserve.py, agent.py with the ops of
# ops_cal.py, ops_files.py and ops_pdf.py). What went wrong or what the
# hub cannot do, Claude notes with the AI room's own `scratchpad`
# command; the guide each session starts with (guide.py) says how. The
# pages are page.py; their scripts and the terminal widget are linked on
# those pages only, so the feature lists none. No settings. The
# migration (schema.py) makes ai_sessions. Its start(app) sets the link's
# login.

from core import feature

from ai import routes, schema, sessions


def start(app):
    """The link's login (core/linkserve.check) is this feature's token
    lookup."""
    app.link_verify = lambda header: sessions.verify(app, header)


FEATURE = feature.Feature(
    name="ai",
    title="AI",
    menu=("AI", "/hub/ai"),
    migrations=schema.MIGRATIONS,
    routes=routes.table,
    start=start,
)
