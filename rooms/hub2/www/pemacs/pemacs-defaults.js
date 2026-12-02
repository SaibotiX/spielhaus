// rooms/hub2/www/pemacs/pemacs-defaults.js — the default shortcut table of the bundle (the local backend's table).
// Written from the rows of app/pemacs/shortcuttable.py for the kept ids: tool.*, pages.menu, cheatsheet, undo, redo, save,
//   panel.close, bar.menu, bar.toggle, settings.open (new), panes.*, the Boxes tab's boxes.*, keyboard.*, ai.open
//   (the AI terminal); the Boxes tab's bar names and labels as the bundle words them.
// window.pemacsDefaults (frozen): shortcuts, the shape of GET /hub/shortcuts.json: {v, page, groups: [[id, title]],
//   actions: [{id, pages, group, label, keys, fields, panel, repeat, contexts, icon}], modes, layout (null),
//   notice_seconds (4), frame_tabs (true)}. pemacsStore.shortcuts() copies it; pemacs-keys.js adds its actions
//   to a hub table that lacks them. Data only; ES2017.

(function () {
  "use strict";

  var SHORTCUTS = {"v": 1, "page": "viewer",
   "groups": [["tools", "Tools"], ["panels", "File, View and Settings"], ["editing", "Undo, redo, save and the shortcuts"], ["panel", "Inside a window"], ["boxes", "Boxes"], ["keyboard", "Keyboard mode"], ["panes", "Split screen"], ["ai", "AI"]],
   "actions": [
    {"id": "tool.text", "pages": ["viewer"], "group": "tools", "label": "Text tool on or off", "keys": ["T"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Text"},
    {"id": "tool.highlight", "pages": ["viewer"], "group": "tools", "label": "Highlight on or off", "keys": ["L"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Highlight"},
    {"id": "tool.draw", "pages": ["viewer"], "group": "tools", "label": "Draw on or off", "keys": ["D"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Draw"},
    {"id": "tool.picture", "pages": ["viewer"], "group": "tools", "label": "Add or edit images on or off", "keys": ["I"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Image"},
    {"id": "tool.comment", "pages": ["viewer"], "group": "tools", "label": "Comment tool on or off", "keys": ["C"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Comment"},
    {"id": "pages.menu", "pages": ["viewer"], "group": "panels", "label": "Open or close the File menu", "keys": ["G"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "File"},
    {"id": "boxes.edit", "pages": ["viewer"], "group": "boxes", "label": "Boxes: edit mode", "keys": ["B"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Edit"},
    {"id": "boxes.study", "pages": ["viewer"], "group": "boxes", "label": "Boxes: study mode", "keys": ["Shift+B"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Study"},
    {"id": "boxes.reveal", "pages": ["viewer"], "group": "boxes", "label": "Reveal all", "keys": ["Shift+O"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Reveal All"},
    {"id": "boxes.hide", "pages": ["viewer"], "group": "boxes", "label": "Hide all", "keys": ["Shift+H"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Hide All"},
    {"id": "boxes.rect", "pages": ["viewer"], "group": "boxes", "label": "Rectangle tool", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Rectangle"},
    {"id": "boxes.ellipse", "pages": ["viewer"], "group": "boxes", "label": "Ellipse tool", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Ellipse"},
    {"id": "boxes.polygon", "pages": ["viewer"], "group": "boxes", "label": "Free shape tool", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Free Shape"},
    {"id": "boxes.join", "pages": ["viewer"], "group": "boxes", "label": "Group the selected boxes", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Group"},
    {"id": "boxes.split", "pages": ["viewer"], "group": "boxes", "label": "Ungroup the box", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Ungroup"},
    {"id": "boxes.text", "pages": ["viewer"], "group": "boxes", "label": "Question box", "keys": ["Q"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Question"},
    {"id": "boxes.chart", "pages": ["viewer"], "group": "boxes", "label": "Chart for the next shape", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Chart"},
    {"id": "boxes.several", "pages": ["viewer"], "group": "boxes", "label": "Select several boxes", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Select Several"},
    {"id": "boxes.close_shape", "pages": ["viewer"], "group": "boxes", "label": "Finish the free shape", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Finish"},
    {"id": "boxes.cancel_shape", "pages": ["viewer"], "group": "boxes", "label": "Cancel the free shape", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Cancel"},
    {"id": "boxes.outlines", "pages": ["viewer"], "group": "boxes", "label": "See-through boxes while editing", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "See-Through"},
    {"id": "boxes.off", "pages": ["viewer"], "group": "boxes", "label": "Boxes off", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Off"},
    {"id": "panes.split", "pages": ["viewer"], "group": "panes", "label": "Split screen", "keys": ["Shift+P"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Split Screen …"},
    {"id": "panes.next", "pages": ["viewer"], "group": "panes", "label": "Next pane", "keys": ["Shift+N"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Next Pane"},
    {"id": "bar.menu", "pages": ["viewer"], "group": "panels", "label": "The bar's menu", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "View"},
    {"id": "bar.toggle", "pages": ["viewer"], "group": "panels", "label": "Show or hide the bar", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Bar"},
    {"id": "settings.open", "pages": ["viewer"], "group": "panels", "label": "Open the Settings window", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Settings"},
    {"id": "undo", "pages": ["viewer"], "group": "editing", "label": "Undo", "keys": ["Ctrl+Z"], "fields": false, "panel": false, "repeat": true, "contexts": [], "icon": "Undo"},
    {"id": "redo", "pages": ["viewer"], "group": "editing", "label": "Redo", "keys": ["Ctrl+Y", "Ctrl+Shift+Z"], "fields": false, "panel": false, "repeat": true, "contexts": [], "icon": "Redo"},
    {"id": "save", "pages": ["viewer"], "group": "editing", "label": "Save your notes", "keys": ["Ctrl+S"], "fields": true, "panel": false, "repeat": false, "contexts": [], "icon": ""},
    {"id": "cheatsheet", "pages": ["viewer"], "group": "editing", "label": "Show the shortcuts", "keys": ["?"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Shortcuts"},
    {"id": "panel.close", "pages": ["viewer"], "group": "panel", "label": "Close the panel", "keys": ["Esc"], "fields": true, "panel": true, "repeat": false, "contexts": [], "icon": ""},
    {"id": "keyboard.toggle", "pages": ["viewer"], "group": "keyboard", "label": "Keyboard mode on or off", "keys": ["E"], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "Keyboard"},
    {"id": "keyboard.next", "pages": [], "group": "keyboard", "label": "Next line", "keys": ["N", "Down"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Next Line"},
    {"id": "keyboard.previous", "pages": [], "group": "keyboard", "label": "Previous line", "keys": ["P", "Up"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Previous Line"},
    {"id": "keyboard.forward", "pages": [], "group": "keyboard", "label": "Next word", "keys": ["F", "Ctrl+F"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Next Word"},
    {"id": "keyboard.back", "pages": [], "group": "keyboard", "label": "Previous word", "keys": ["B", "Ctrl+B"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Previous Word"},
    {"id": "keyboard.start", "pages": [], "group": "keyboard", "label": "Start of the line", "keys": ["A", "Home"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Line Start"},
    {"id": "keyboard.end", "pages": [], "group": "keyboard", "label": "End of the line", "keys": ["E", "End"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Line End"},
    {"id": "keyboard.paragraph_next", "pages": [], "group": "keyboard", "label": "Next paragraph", "keys": ["]"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Next Paragraph"},
    {"id": "keyboard.paragraph_previous", "pages": [], "group": "keyboard", "label": "Previous paragraph", "keys": ["["], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Previous Paragraph"},
    {"id": "keyboard.page_next", "pages": [], "group": "keyboard", "label": "Next page", "keys": ["PgDn"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Next Page"},
    {"id": "keyboard.page_previous", "pages": [], "group": "keyboard", "label": "Previous page", "keys": ["PgUp"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Previous Page"},
    {"id": "keyboard.mark", "pages": [], "group": "keyboard", "label": "Set the mark", "keys": ["Space"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Set the Mark"},
    {"id": "keyboard.draw", "pages": [], "group": "keyboard", "label": "Draw a box per line from the mark", "keys": ["Enter"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Box per Line"},
    {"id": "keyboard.draw_one", "pages": [], "group": "keyboard", "label": "Draw one box from the mark", "keys": ["Shift+Enter"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "One Box"},
    {"id": "keyboard.leave", "pages": [], "group": "keyboard", "label": "Drop the mark, or leave", "keys": ["Esc"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Drop the Mark"},
    {"id": "keyboard.screen_next", "pages": [], "group": "keyboard", "label": "Next screen", "keys": ["V"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Next Screen"},
    {"id": "keyboard.screen_previous", "pages": [], "group": "keyboard", "label": "Previous screen", "keys": ["Shift+V"], "fields": false, "panel": false, "repeat": true, "contexts": ["keyboard"], "icon": "Previous Screen"},
    {"id": "keyboard.recenter", "pages": [], "group": "keyboard", "label": "Centre the line", "keys": ["L", "Ctrl+L"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Centre the Line"},
    {"id": "keyboard.edit", "pages": [], "group": "keyboard", "label": "Hold the shape under the cursor", "keys": ["Shift+E"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Edit Mode"},
    {"id": "keyboard.delete", "pages": [], "group": "keyboard", "label": "Delete the shape under the cursor", "keys": ["Delete", "Backspace"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Delete Shape"},
    {"id": "keyboard.exchange", "pages": [], "group": "keyboard", "label": "Go to the other end", "keys": ["X"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Other End"},
    {"id": "keyboard.options", "pages": [], "group": "keyboard", "label": "Open the box options", "keys": ["O"], "fields": false, "panel": false, "repeat": false, "contexts": ["keyboard"], "icon": "Box Options"},
    {"id": "ai.open", "pages": ["viewer"], "group": "ai", "label": "Open the AI terminal", "keys": [], "fields": false, "panel": false, "repeat": false, "contexts": [], "icon": "AI"}
   ],
   "modes": [["keyboard", "In Keyboard mode"]],
   "layout": null, "notice_seconds": 4, "frame_tabs": true};

  function freeze(value) {
    if (value && typeof value === "object") {
      Object.keys(value).forEach(function (key) { freeze(value[key]); });
      Object.freeze(value);
    }
    return value;
  }

  window.pemacsDefaults = Object.freeze({ shortcuts: freeze(SHORTCUTS) });
}());
