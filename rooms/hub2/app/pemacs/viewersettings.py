# rooms/hub2/app/pemacs/viewersettings.py — the viewer's Settings window
# object of Pemacs: its check and its storage as the JSON Settings value
# pemacs.settings (prefs.py).
# The object: {open, outlines, beside, keyboard_with_edit, frame_tabs};
# DEFAULTS for missing keys; "" stored when it equals DEFAULTS.
# A refusal sentence never repeats what was sent; nothing is logged.

import json

from pemacs import prefs

DEFAULTS = {"open": "one", "outlines": False, "beside": False,
            "keyboard_with_edit": False, "frame_tabs": True}
_CHOICES = {"open": ("one", "two")}
SETTINGS_REFUSED = "Not saved: the settings could not be read."


def dumps(value):
    """The one canonical text of a JSON value (sorted, compact)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def check_settings(value):
    """The full settings object (DEFAULTS for missing keys), else
    ValueError(SETTINGS_REFUSED)."""
    if not isinstance(value, dict) or not set(value) <= set(DEFAULTS):
        raise ValueError(SETTINGS_REFUSED)
    out = dict(DEFAULTS)
    out.update(value)
    for key, default in DEFAULTS.items():
        if isinstance(default, bool):
            ok = isinstance(out[key], bool)
        else:
            ok = isinstance(out[key], str) and out[key] in _CHOICES[key]
        if not ok:
            raise ValueError(SETTINGS_REFUSED)
    return out


def settings_get(db):
    """The settings object in effect (DEFAULTS when nothing valid)."""
    text = prefs.SETTINGS.value(db)
    try:
        return check_settings(json.loads(text)) if text \
            else dict(DEFAULTS)
    except (ValueError, RecursionError):
        return dict(DEFAULTS)


def settings_save(db, value):
    """Stores the checked object ("" when it equals DEFAULTS); the full
    object."""
    clean = check_settings(value)
    if not prefs.save(db, prefs.SETTINGS,
                      "" if clean == DEFAULTS else dumps(clean)):
        raise ValueError(SETTINGS_REFUSED)
    return clean
