# rooms/hub2/app/pemacs/shortcuttable.py — the one table of the actions of Pemacs,
# the hub's PDF viewer, with their default keys: the server's twin of
# window.pemacsDefaults.shortcuts in www/pemacs/pemacs-defaults.js (the
# same ids, labels, keys, flags, contexts and bar names, in the same
# order; only `pages` names no page but the viewer). An action has an id,
# its pages, its group, its label (the Shortcuts page's sentence), up to
# two default keys, its flags, its contexts (a mode of the viewer page
# that holds the action's keys too; a key is held per scope, a page or a
# context) and its bar name (the word Pemacs draws on a button, tab entry
# or favourite that runs the id, at most ICON_MAX characters; '' for an
# action that has none). Also the keys the Shortcuts page refuses and the
# caps of the stored value. Data only: shortcuts.py imports every name and
# holds the rules. No log line.

PAGES = ("viewer",)
# The modes of the viewer page whose actions hold keys of their own.
CONTEXTS = ("keyboard",)
# The words after the label of a mode's row on the Shortcuts page and in
# Try a key.
CONTEXT_WORDS = {"keyboard": "In Keyboard mode"}
MAX_TEXT = 8000         # the stored text's cap (prefs.SHORTCUTS)
KEY_MAX = 40            # one typed or written key
MAX_IDS = 128           # actions with a change in the stored text (above
#                         the table's size, so every action can change)
MAX_KEYS = 2            # keys per action
ICON_MAX = 20           # a bar name: "Previous Paragraph" fits

GROUPS = (
    ("tools", "Tools"), ("panels", "File, View and Settings"),
    ("editing", "Undo, redo, save and the shortcuts"),
    ("panel", "Inside a window"), ("boxes", "Boxes"),
    ("keyboard", "Keyboard mode"), ("panes", "Split screen"),
    ("ai", "AI"),
)


# One action per line: id | pages | group | label | default keys (written
# forms, a space between two) | flags (fields: also in fields, with Ctrl
# or Alt only; panel: only inside a window; repeat: a held key repeats) |
# contexts (the modes that hold the keys too; an action without a page
# lives in its modes only) | bar name ('' for none).
_TABLE = """
tool.text | viewer | tools | Text tool on or off | T | | | Text
tool.highlight | viewer | tools | Highlight on or off | L | | | Highlight
tool.draw | viewer | tools | Draw on or off | D | | | Draw
tool.picture | viewer | tools | Add or edit images on or off | I | | | Image
tool.comment | viewer | tools | Comment tool on or off | C | | | Comment
pages.menu | viewer | panels | Open or close the File menu | G | | | File
boxes.edit | viewer | boxes | Boxes: edit mode | B | | | Edit
boxes.study | viewer | boxes | Boxes: study mode | Shift+B | | | Study
boxes.reveal | viewer | boxes | Reveal all | Shift+O | | | Reveal All
boxes.hide | viewer | boxes | Hide all | Shift+H | | | Hide All
boxes.rect | viewer | boxes | Rectangle tool | | | | Rectangle
boxes.ellipse | viewer | boxes | Ellipse tool | | | | Ellipse
boxes.polygon | viewer | boxes | Free shape tool | | | | Free Shape
boxes.join | viewer | boxes | Group the selected boxes | | | | Group
boxes.split | viewer | boxes | Ungroup the box | | | | Ungroup
boxes.text | viewer | boxes | Question box | Q | | keyboard | Question
boxes.chart | viewer | boxes | Chart for the next shape | | | | Chart
boxes.several | viewer | boxes | Select several boxes | | | | Select Several
boxes.close_shape | viewer | boxes | Finish the free shape | | | | Finish
boxes.cancel_shape | viewer | boxes | Cancel the free shape | | | | Cancel
boxes.outlines | viewer | boxes | See-through boxes while editing | | | | \
See-Through
boxes.off | viewer | boxes | Boxes off | | | | Off
panes.split | viewer | panes | Split screen | Shift+P | | | Split Screen …
panes.next | viewer | panes | Next pane | Shift+N | | | Next Pane
bar.menu | viewer | panels | The bar's menu | | | | View
bar.toggle | viewer | panels | Show or hide the bar | | | | Bar
settings.open | viewer | panels | Open the Settings window | | | | Settings
undo | viewer | editing | Undo | Ctrl+Z | repeat | | Undo
redo | viewer | editing | Redo | Ctrl+Y Ctrl+Shift+Z | repeat | | Redo
save | viewer | editing | Save your notes | Ctrl+S | fields | |
cheatsheet | viewer | editing | Show the shortcuts | ? | | | Shortcuts
panel.close | viewer | panel | Close the panel | Esc | fields panel | |
keyboard.toggle | viewer | keyboard | Keyboard mode on or off | E | | | \
Keyboard
keyboard.next | | keyboard | Next line | N Down | repeat | keyboard | Next \
Line
keyboard.previous | | keyboard | Previous line | P Up | repeat | keyboard | \
Previous Line
keyboard.forward | | keyboard | Next word | F Ctrl+F | repeat | keyboard | \
Next Word
keyboard.back | | keyboard | Previous word | B Ctrl+B | repeat | keyboard | \
Previous Word
keyboard.start | | keyboard | Start of the line | A Home | repeat | \
keyboard | Line Start
keyboard.end | | keyboard | End of the line | E End | repeat | keyboard | \
Line End
keyboard.paragraph_next | | keyboard | Next paragraph | ] | repeat | \
keyboard | Next Paragraph
keyboard.paragraph_previous | | keyboard | Previous paragraph | [ | repeat \
| keyboard | Previous Paragraph
keyboard.page_next | | keyboard | Next page | PgDn | repeat | keyboard | \
Next Page
keyboard.page_previous | | keyboard | Previous page | PgUp | repeat | \
keyboard | Previous Page
keyboard.mark | | keyboard | Set the mark | Space | | keyboard | Set the Mark
keyboard.draw | | keyboard | Draw a box per line from the mark | Enter | | \
keyboard | Box per Line
keyboard.draw_one | | keyboard | Draw one box from the mark | Shift+Enter | \
 | keyboard | One Box
keyboard.leave | | keyboard | Drop the mark, or leave | Esc | | keyboard | \
Drop the Mark
keyboard.screen_next | | keyboard | Next screen | V | repeat | keyboard | \
Next Screen
keyboard.screen_previous | | keyboard | Previous screen | Shift+V | repeat \
| keyboard | Previous Screen
keyboard.recenter | | keyboard | Centre the line | L Ctrl+L | | keyboard | \
Centre the Line
keyboard.edit | | keyboard | Hold the shape under the cursor | Shift+E | | \
keyboard | Edit Mode
keyboard.delete | | keyboard | Delete the shape under the cursor | Delete \
Backspace | | keyboard | Delete Shape
keyboard.exchange | | keyboard | Go to the other end | X | | keyboard | \
Other End
keyboard.options | | keyboard | Open the box options | O | | keyboard | \
Box Options
ai.open | viewer | ai | Open the AI terminal | | | | AI
"""


def _action(line):
    action_id, pages, group, label, keys, flags, contexts, icon = \
        [part.strip() for part in line.split("|")]
    flags = flags.split()
    return {"id": action_id, "pages": tuple(pages.split()), "group": group,
            "label": label, "keys": tuple(keys.split()),
            "fields": "fields" in flags, "panel": "panel" in flags,
            "repeat": "repeat" in flags, "contexts": tuple(contexts.split()),
            "icon": icon}


ACTIONS = tuple(_action(line) for line in _TABLE.strip().splitlines())

# The viewer's own keys (pdf.js's viewer), each in its written form;
# Ctrl+Plus covers Ctrl+Shift+= and Ctrl+- its sign alone, while
# Ctrl+Shift+- reads as Ctrl+_ on many layouts. A mode's action may take
# them (the mode owns its keys while it is on).
VIEWER_KEYS = frozenset("""
Ctrl+F Ctrl+Shift+F Ctrl+G Ctrl+Shift+G Ctrl+Plus Ctrl+= Ctrl+- Ctrl+_ Ctrl+0
Ctrl+Shift+0 Ctrl+Up Ctrl+Down Ctrl+Shift+Up Ctrl+Shift+Down Ctrl+A Ctrl+P
Ctrl+Alt+P Ctrl+Alt+G J K N P S H R F4 Space Enter Backspace Delete PgUp
PgDn Home End Up Down Left Right Esc Shift+Space Shift+Up Shift+Down Shift+R
Ctrl+Left Ctrl+Right Ctrl+Backspace Ctrl+Delete Alt+Backspace
Shift+Backspace Shift+Delete
""".split())
# The keys the browser keeps for itself: a page never receives them.
RESERVED = frozenset("""
Ctrl+N Ctrl+T Ctrl+W Ctrl+Shift+W Ctrl+Shift+P Ctrl+Q Ctrl+Shift+Q Ctrl+Tab
Ctrl+Shift+Tab F11
""".split())
# Copy, cut and paste: refused on every page.
CLIPBOARD_KEYS = frozenset(("Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Shift+V"))
# The chords that edit the text of a field: an action of a window that also
# acts in fields never takes them.
TEXT_KEYS = frozenset("""
Ctrl+A Ctrl+C Ctrl+V Ctrl+X Ctrl+Left Ctrl+Right Ctrl+Home Ctrl+End
Ctrl+Backspace Ctrl+Delete
""".split())
BLOCKED_KEY = "Ctrl+O"
