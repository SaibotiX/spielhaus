# rooms/hub2/app/pemacs/__init__.py — the pemacs feature: what the viewer's
# bundle (www/pemacs) keeps on the server. It has no menu entry; its
# Settings fold links the Shortcuts page.
#   state.py         one file's state (boxes, groups, charts) with its rev
#   chart.py         the check of a chart box's data
#   viewersettings.py  the viewer's Settings window object
#   layout.py        the windows' places and a file's split screen
#   shortcuts.py     the shortcut rules (shortcuttable.py, shortcutwords.py)
#   shortcutpage.py  the Shortcuts page and GET /hub/shortcuts.json
#   routes.py        the routing table
#   prefs.py         the Settings values; schema.py the tables
#   store.py         the door to files.documents
# The viewer's AI window is an iframe of the ai feature's terminal page
# (/hub/ai/frame); nothing here talks to the AI room. The viewer asks
# GET /hub/documents/<id>/pemacs/rev to merge the boxes Claude changes.

from core import feature
from pemacs import prefs, routes, schema

FEATURE = feature.Feature(
    name="pemacs",
    title="Pemacs",
    migrations=schema.MIGRATIONS,
    routes=routes.table,
    settings=prefs.DEFINITIONS,
    styles=["pemacs/shortcuts.css"],
    export=schema.export,
    settings_links=[("Shortcuts", "/hub/settings/shortcuts")],
)
