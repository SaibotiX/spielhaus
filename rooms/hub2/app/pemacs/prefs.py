# rooms/hub2/app/pemacs/prefs.py — the Settings values of Pemacs, stored
# under "pemacs.<key>". Two are drawn in the Pemacs fold of /hub/settings
# and handed to the viewer by GET /hub/shortcuts.json (`notice_seconds`,
# `frame_tabs`); three are JSON values that are never drawn, whose shape
# the owning module checks before the save:
#   settings       the viewer's Settings window (viewersettings.py)
#   shortcuts      the user's changed keys (shortcuts.check_stored)
#   viewer_layout  the windows' places (layout.check_stored)
# "" is every JSON value's default, so a reset leaves no row. Imports
# nothing of Pemacs, so every module may read these.

from core import settings

Definition = settings.Definition

NOTICE_SECONDS = Definition(
    "saved_notice_seconds", "int", "4", "Seconds a notice stays", min=0,
    max=30, hint="A plain notice at the bottom of the viewer, such as "
    "“Saved as version 12.”, hides itself after this many "
    "seconds; 0 keeps it until you tap it. A refusal always stays.")
FRAME_TABS = Definition(
    "frame_tabs", "switch", "on", "Open new windows as tabs",
    hint="A window you open while another is open becomes a tab of it; "
    "drag a tab out to stand alone.")
SETTINGS_MAX = 2000
SHORTCUTS_MAX = 8000
LAYOUT_MAX = 4000
SETTINGS = Definition("settings", "json", "", "Pemacs settings",
                      max=SETTINGS_MAX)
SHORTCUTS = Definition("shortcuts", "json", "", "Shortcuts",
                       max=SHORTCUTS_MAX)
VIEWER_LAYOUT = Definition("viewer_layout", "json", "", "Viewer layout",
                           max=LAYOUT_MAX)

DEFINITIONS = [NOTICE_SECONDS, FRAME_TABS, SETTINGS, SHORTCUTS, VIEWER_LAYOUT]


def save(database, definition, text):
    """Store one value (its own check has passed); True when stored."""
    errors, _changed = settings.save(database, [(definition, text)])
    return not errors
