// rooms/hub2/www/pemacs/pemacs-boxes-tab.js — the Boxes tab's element #hubBoxesBar and the File fold "Boxes (Image occlusion)".
// Registers hubBoxes.register("tab", {build, refresh, onSelect(ids), onCorners(n)}).
// #hubBoxesBar (role toolbar; the bar adopts it): every button carries data-hub-action=<id> and runs hubKeys.run(id).
//   All modes: Edit · Study · Off (hubBoxToEdit, hubBoxToStudy, hubBoxOff; one pressed).
//   Edit: Rectangle · Ellipse · Free Shape · Question (hubBoxTool-rect, -ellipse, -polygon, -text; one pressed) |
//     Chart (hubBoxChartTool, pressed from hubChartBox.toolOn()) | Group · Ungroup (hubBoxJoin with 2+ selected, hubBoxSplit
//     with one selected box of a group of 2+) | Select Several (hubBoxSeveral, coarse pointers only) | Finish · Cancel
//     (hubBoxClose with 3+ corners, hubBoxCancelShape with 1+) | Keyboard (hubBoxKeyboard, pressed from hubTextCursor.isOn())
//     · See-Through (hubBoxOutlines, settings().outlines) | Settings (hubBoxSettings).
//   Study: Reveal All · Hide All (hubBoxRevealAll, hubBoxHideAll).
// Handlers registered here (hubKeys.on, false outside edit mode unless said): boxes.off (edit or study), boxes.rect,
//   boxes.ellipse, boxes.polygon, boxes.join, boxes.split, boxes.several, boxes.close_shape, boxes.cancel_shape,
//   boxes.outlines. Others' handlers: boxes.edit, boxes.study, boxes.reveal, boxes.hide (pemacs-boxes.js), boxes.text
//   (pemacs-textboxes.js), boxes.chart (pemacs-chart-box.js), keyboard.toggle (pemacs-textcursor.js), settings.open.
// The fold (hubPages.ready, hubPages.section "Boxes (Image occlusion)" #hubBoxesForm, before #hubShortcuts): Edit · Study ·
//   Off (#hubBoxesEdit, #hubBoxesStudy, #hubBoxesOff, aria-pressed).
// Every refresh tells hubTextCursor.modeChanged the mode; a MutationObserver on the root's data-hub-mode repaints Keyboard.
// Reads window.hubBoxes, hubKeys, hubPages, hubChartBox, hubTextCursor, pemacsSettings (set, for See-Through). createElement and textContent only. ES2017.
(function () {
  "use strict";

  var TOOLS = [["rect", "Rectangle"], ["ellipse", "Ellipse"], ["polygon", "Free Shape"], ["text", "Question"]];
  var SOME = ["hubBoxJoin", "hubBoxSplit", "hubBoxClose", "hubBoxCancelShape"];
  var MODES = [["hubBoxToEdit", "Edit", "boxes.edit", "edit"], ["hubBoxToStudy", "Study", "boxes.study", "study"], ["hubBoxOff", "Off", "boxes.off", "off"]];
  var parts = {}, bar = null, selected = [], corners = 0, fold = {};

  function host() { return window.hubBoxes; }
  function editing() { return !!host() && host().mode() === "edit"; }
  function inEdit(fn) { return function () { if (!editing()) { return false; } fn(); return true; }; }
  function editor(fn) { return function () { var e = host().editor(); if (e) { fn(e); } }; }
  function run(id) { return function () { if (window.hubKeys) { window.hubKeys.run(id); } }; }
  function pressed(id, on) { parts[id].setAttribute("aria-pressed", String(!!on)); }
  function coarse() { return !!window.matchMedia && window.matchMedia("(pointer: coarse)").matches; }
  function cursor() { return window.hubTextCursor || null; }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    if (text) { element.textContent = text; }
    return element;
  }
  function button(id, text, modes, action, toggle) {
    var element = make("button", { type: "button", id: id, "class": "hub-action", "data-hub-modes": modes, "data-hub-action": action }, text);
    if (toggle) { element.setAttribute("aria-pressed", "false"); }
    element.addEventListener("click", run(action)); parts[id] = element;
    return bar.appendChild(element);
  }
  function gap(modes) { var s = bar.appendChild(make("span", { "class": "hub-boxes-gap", "data-hub-modes": modes, "aria-hidden": "true" })); return s; }
  function choice(element) { element.setAttribute("data-hub-choice", ""); return element; }   // a choice closes the dropdown

  function build() {
    if (bar) { return; }
    bar = make("div", { id: "hubBoxesBar", "class": "hub-boxes-bar", role: "toolbar", "aria-label": "Boxes" });
    MODES.forEach(function (m) { choice(button(m[0], m[1], "off edit study", m[2], true)); });
    gap("edit");
    TOOLS.forEach(function (t) { choice(button("hubBoxTool-" + t[0], t[1], "edit", "boxes." + t[0], true)); });
    gap("edit");
    choice(button("hubBoxChartTool", "Chart", "edit", "boxes.chart", true));
    gap("edit");
    button("hubBoxJoin", "Group", "edit", "boxes.join", false);
    button("hubBoxSplit", "Ungroup", "edit", "boxes.split", false);
    button("hubBoxSeveral", "Select Several", "edit", "boxes.several", true);
    button("hubBoxClose", "Finish", "edit", "boxes.close_shape", false);
    button("hubBoxCancelShape", "Cancel", "edit", "boxes.cancel_shape", false);
    gap("edit");
    choice(button("hubBoxKeyboard", "Keyboard", "edit", "keyboard.toggle", true)).classList.add("hub-keyboard-only");
    button("hubBoxOutlines", "See-Through", "edit", "boxes.outlines", true);
    gap("edit");
    choice(button("hubBoxSettings", "Settings", "edit", "settings.open", false));
    button("hubBoxRevealAll", "Reveal All", "study", "boxes.reveal", false);
    button("hubBoxHideAll", "Hide All", "study", "boxes.hide", false);
    if (window.MutationObserver) { new MutationObserver(paintKeyboard).observe(document.documentElement, { attributes: true, attributeFilter: ["data-hub-mode"] }); }
    var toolbar = document.getElementById("toolbarContainer");
    if (toolbar && toolbar.parentNode) { toolbar.parentNode.insertBefore(bar, toolbar.nextSibling); } else { document.body.appendChild(bar); }
    if (window.hubPages) { window.hubPages.ready(buildFold); }
    refresh();
  }
  function refresh() {
    var h = host(), mode;
    if (!bar || !h) { return; }
    mode = h.mode(); bar.classList.toggle("hub-boxes-bar-edit", mode === "edit");
    Array.prototype.forEach.call(bar.querySelectorAll("[data-hub-modes]"), function (element) {
      var shown = element.getAttribute("data-hub-modes").split(" ").indexOf(mode) !== -1;
      if (!shown) { element.hidden = true; } else if (SOME.indexOf(element.id) === -1) { element.hidden = false; }
    });
    MODES.forEach(function (m) { pressed(m[0], mode === m[3]); });
    TOOLS.forEach(function (t) { pressed("hubBoxTool-" + t[0], h.tool() === t[0]); });
    pressed("hubBoxChartTool", !!window.hubChartBox && window.hubChartBox.toolOn());
    pressed("hubBoxSeveral", h.several()); parts.hubBoxSeveral.hidden = mode !== "edit" || !coarse();
    pressed("hubBoxOutlines", h.settings().outlines === true);
    paintSelected(); paintCorners();
    if (cursor()) { cursor().modeChanged(mode); }
    paintKeyboard(); paintFold();
  }
  function paintKeyboard() { if (parts.hubBoxKeyboard) { pressed("hubBoxKeyboard", !!cursor() && cursor().isOn()); } }
  function paintSelected() {
    var h = host(), one = selected.length === 1 ? h.boxes().filter(function (b) { return b.id === selected[0]; })[0] : null, edit = editing();
    parts.hubBoxJoin.hidden = !edit || selected.length < 2;
    parts.hubBoxSplit.hidden = !edit || !one || h.groupOf(one.number).length < 2;
  }
  function paintCorners() { parts.hubBoxClose.hidden = !editing() || corners < 3; parts.hubBoxCancelShape.hidden = !editing() || corners === 0; }
  function onSelect(ids) { selected = ids.slice(); if (bar) { paintSelected(); } }
  function onCorners(n) { corners = n; if (bar) { paintCorners(); } }

  // --- the File fold ---------------------------------------------------------------------------------------------------------
  function buildFold() {
    var pages = window.hubPages, form = pages.section("Boxes (Image occlusion)", "hubBoxesForm", function () {}), sheet, row;
    if (!form) { return; }
    sheet = pages.element("hubShortcuts");
    if (sheet && sheet.parentNode && form.parentNode) { sheet.parentNode.insertBefore(form.parentNode, sheet); }
    row = form.appendChild(make("p", { "class": "hub-boxes-modes" }));
    [["hubBoxesEdit", "Edit", "edit"], ["hubBoxesStudy", "Study", "study"], ["hubBoxesOff", "Off", "off"]].forEach(function (b) {
      var element = row.appendChild(make("button", { type: "button", id: b[0], "class": "hub-action", "aria-pressed": "false" }, b[1]));
      element.addEventListener("click", function () { if (host()) { host().setMode(b[2]); } });
      fold[b[2]] = element;
    });
    paintFold();
  }
  function paintFold() { var h = host(); Object.keys(fold).forEach(function (m) { fold[m].setAttribute("aria-pressed", String(!!h && h.mode() === m)); }); }

  // --- the handlers ---------------------------------------------------------------------------------------------------------
  function off() { var h = host(); if (!h || h.mode() === "off") { return false; } h.setMode("off"); return true; }
  function splitSelected() { var h = host(), e = h.editor(), ids = e ? e.selected() : []; ids.forEach(function (id) { h.split(id); }); }
  function toggleOutlines() {     // through pemacsSettings, so its cached values and window stay in step
    var h = host(), value = h.settings().outlines !== true;
    if (window.pemacsSettings) { window.pemacsSettings.set({ outlines: value }); } else { h.postSetting("outlines", value); }
  }
  if (window.hubKeys) {
    window.hubKeys.on("boxes.off", off);
    TOOLS.slice(0, 3).forEach(function (t) { window.hubKeys.on("boxes." + t[0], inEdit(function () { host().setTool(t[0]); })); });
    window.hubKeys.on("boxes.join", inEdit(function () { host().join(); }));
    window.hubKeys.on("boxes.split", inEdit(splitSelected));
    window.hubKeys.on("boxes.several", inEdit(function () { host().setSeveral(!host().several()); }));
    window.hubKeys.on("boxes.close_shape", inEdit(editor(function (e) { e.closeShape(); })));
    window.hubKeys.on("boxes.cancel_shape", inEdit(editor(function (e) { e.cancel(); })));
    window.hubKeys.on("boxes.outlines", inEdit(toggleOutlines));
  }
  if (window.hubBoxes) { window.hubBoxes.register("tab", { build: build, refresh: refresh, onSelect: onSelect, onCorners: onCorners }); }
}());
