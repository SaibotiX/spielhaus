// rooms/hub2/www/pemacs/pemacs-textcursor-bar.js — the bar's section "Keyboard" of Keyboard mode: the pressed badge, the place, the mark's note and four buttons.
// The section titled "Keyboard"; fixed Title Case labels.
// The section (built once): div#hubKeyboardSection.hub-keyboard-section (role toolbar), button#hubKeyboardBadge
// "Keyboard" (aria-pressed true, data-hub-action keyboard.toggle: a tap leaves the mode), span#hubKeyboardWhere (the
// place "p. 2 · line 4 · word 3"), span#hubKeyboardMark ("Marked", hidden without a mark), span#hubKeyboardHeld
// ("Edit Mode", hidden unless a shape is held) and the buttons Mark (keyboard.mark), Draw (keyboard.draw), Draw One Box
// (keyboard.draw_one), Drop the Mark (keyboard.leave); a click runs the id through hubKeys.run and gives the focus back
// to the page's layer (hubTextCursor.focusLayer).
// API window.hubTextCursorBar (frozen): show() (hubBar.add("keyboard", section, {keep, title: "Keyboard"}) when absent),
// hide() (hubBar.remove("keyboard")), update(where, marked), held(on).
// Reads hubBar (add, remove, has), hubKeys.run, hubTextCursor.focusLayer at call time. Posts nothing; stores nothing;
// no key listener. createElement and textContent only; ES2017.

(function () {
  "use strict";

  var TITLE = "Keyboard", MARKED = "Marked", HELD = "Edit Mode";
  var KEEP = ["hubKeyboardWhere", "hubKeyboardMark", "hubKeyboardHeld"];
  var ENTRIES = [["hubKeyboardMarkButton", "keyboard.mark", "Mark"], ["hubKeyboardDraw", "keyboard.draw", "Draw"],
    ["hubKeyboardDrawOne", "keyboard.draw_one", "Draw One Box"], ["hubKeyboardDropMark", "keyboard.leave", "Drop the Mark"]];
  var section = null, parts = {};

  function cursor() { return window.hubTextCursor || null; }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function button(id, text, action, work) {
    var node = section.appendChild(make("button", { type: "button", id: id, "class": "hub-action", "data-hub-action": action }, text));
    node.addEventListener("click", work);
    return node;
  }
  function run(action) { if (window.hubKeys) { window.hubKeys.run(action); } }
  function focusLayer() { if (cursor()) { cursor().focusLayer(); } }
  function build() {
    if (section) { return; }
    section = make("div", { id: "hubKeyboardSection", "class": "hub-keyboard-section", role: "toolbar", "aria-label": TITLE });
    parts.badge = button("hubKeyboardBadge", TITLE, "keyboard.toggle", function () { run("keyboard.toggle"); });
    parts.badge.setAttribute("aria-pressed", "true");
    parts.badge.setAttribute("data-hub-choice", "");
    parts.where = section.appendChild(make("span", { id: "hubKeyboardWhere", "class": "hub-keyboard-where" }));
    parts.mark = section.appendChild(make("span", { id: "hubKeyboardMark", "class": "hub-keyboard-mark" }, MARKED));
    parts.mark.hidden = true;
    parts.held = section.appendChild(make("span", { id: "hubKeyboardHeld", "class": "hub-keyboard-held" }, HELD));
    parts.held.hidden = true;
    ENTRIES.forEach(function (e) { button(e[0], e[2], e[1], function () { run(e[1]); focusLayer(); }); });
  }
  function show() {
    build();
    if (window.hubBar && !window.hubBar.has("keyboard")) {
      window.hubBar.add("keyboard", section, { keep: KEEP.slice(), title: TITLE });
    }
  }
  function hide() { if (window.hubBar) { window.hubBar.remove("keyboard"); } }
  function update(where, marked) {
    if (!section) { return; }
    parts.where.textContent = where || "";
    parts.mark.hidden = !marked;
  }
  function held(on) { if (section) { parts.held.hidden = !on; } }

  window.hubTextCursorBar = Object.freeze({ show: show, hide: hide, update: update, held: held });
}());
