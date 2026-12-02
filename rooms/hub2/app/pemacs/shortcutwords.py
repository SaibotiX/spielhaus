# rooms/hub2/app/pemacs/shortcutwords.py — the sentences of the Shortcuts page:
# the refusals of a key, the notes beside an accepted one and the notices
# after a save or a reset. Data only: shortcuts.py imports every name and
# is the one place that uses them, shortcutpage.py reads them through
# shortcuts. No log line.

UNREADABLE = "{label}: write a key such as T, Shift+S or Ctrl+Enter."
VIEWER = "{label}: the viewer itself uses {key}; choose another key."
BLOCKED = ("{label}: Ctrl+O stays blocked, so the viewer never opens a file "
           "from your computer.")
BROWSER = ("{label}: the browser keeps {key} for itself, so the hub "
           "never receives it.")
CLIPBOARD = ("{label}: {key} copies, cuts or pastes everywhere; choose "
             "another key.")
TAB = "{label}: {key} moves between fields and buttons; choose another key."
ALTGR = ("{label}: {key} types a character on many keyboards (Ctrl+Alt "
         "works as AltGr); choose another key.")
SHIFT_DIGIT = ("{label}: {key} gives a different character on each keyboard "
               "layout; choose another key.")
TAKEN = '{label}: {key} is already the key of "{other}".'
SAME = "{label}: the second key is the same as the first."
PANEL_KEY = ("{label}: {key} would fire while you type in the window; use "
             "Esc, a function key or a key with Ctrl or Alt.")
TEXT_KEY = ("{label}: {key} edits the text you type in the window; choose "
            "another key.")
ALT_SHIFT_NOTE = ("On some systems Alt+Shift switches the keyboard layout; "
                  "press it in Try a key first.")
ALT_NOTE = ("Alt with a letter can open the browser's menus; press it in "
            "Try a key first.")
SAVED = "Saved. Files you open from now on use the new keys."
RESET_DONE = "Every shortcut is back to its default."
