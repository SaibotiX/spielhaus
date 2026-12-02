// rooms/hub2/www/pemacs/pemacs-bar-tabs.js — the tabs of the viewer's bar: the tab buttons, the dropdowns, row 2,
// the entries, the gear line, minimise and reopen.
// Tabs File, View, Tools, Boxes, Keyboard, AI; the gear line opens the Settings window (pemacsSettings.open).
// attach({bar, row1, row2, actions, measure}) once (pemacs-bar.js): a button.hub-bar-tab[data-hub-tab] per tab, one
//   section div.hub-bar-feature[data-hub-section] per tab in row 2, #hubBarMinimise "▴" and #hubBarOpen "▾". A tab
//   shows while the element adopted into its section is in the page and not hidden, or while it holds entries; File,
//   View and Tools always. Boxes' element is #hubBoxesBar, Keyboard's comes through hubBar.add("keyboard", …), the AI
//   tab's one entry (the AI terminal, pemacs-terminal.js) through hubBar.entry("ai", id). A press on Tools, Boxes,
//   Keyboard or AI opens the anchored window "barmore" under it: the section's element, div.hub-bar-entries (the
//   Keyboard tab's registry group beyond the moves, boxes.text, the entries), the Tools tab's five tools
//   (div#hubToolsTab), then the gear line (Boxes, Keyboard). A button press closes the dropdown unless the button
//   is a toggle (aria-pressed, no data-hub-choice). bar.toggle minimises (html[data-hub-bar="min"]; refused in Keyboard mode).
// window.hubBarTabs (frozen): attach, section, openTab, closeTab, openName, entry, dropEntry, minimise, minimised,
//   tabOf, gearLine.
// Reads at call time: hubKeys, hubFrame, hubBarMenu, hubPages, pemacsSettings, hubTextCursor. No storage, no fetch;
//   no key listener on window or document; createElement and textContent only; ES2017.
(function () {
  "use strict";

  var hub = window.hubViewer;
  if (!hub) { return; }

  var TABS = [["file", "File"], ["view", "View"], ["tools", "Tools"], ["boxes", "Boxes"], ["keyboard", "Keyboard"], ["ai", "AI"]];
  var GEARS = ["boxes", "keyboard"];
  var TOOLS = [["tool.comment", "editorCommentButton"], ["tool.highlight", "editorHighlightButton"], ["tool.text", "editorFreeTextButton"],
    ["tool.draw", "editorInkButton"], ["tool.picture", "editorStampButton"]];
  var MOVES = ["keyboard.next", "keyboard.previous", "keyboard.forward", "keyboard.back", "keyboard.start", "keyboard.end",
    "keyboard.paragraph_next", "keyboard.paragraph_previous", "keyboard.page_next", "keyboard.page_previous"];
  var EXTRA = { keyboard: ["boxes.text"] };
  var TAB_OF = { tools: "tools", boxes: "boxes", keyboard: "keyboard", ai: "ai", editing: "view", panels: "file", panes: "file" };
  var ALWAYS = ["file", "view", "tools"];
  var WIDTH = 320;
  var MINIMISE = "Minimise the Bar", SHOW = "Show the Bar", SETTINGS = "Settings";
  var TOOLS_OFF = "Tools are off for this file.";
  var STAYS = "The bar stays while Keyboard mode is on.";
  var S = { bar: null, row1: null, row2: null, actions: function () { return {}; }, tabs: {}, titles: {}, sections: {},
    elements: {}, observers: {}, entries: {}, pending: [], answered: false, open: null, minimise: null, openButton: null,
    resize: null, measure: function () {} };

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function byId(id) { return document.getElementById(id); }
  function root() { return document.documentElement; }
  function actionOf(id) { var all = S.actions(); return all && all[id] ? all[id] : null; }
  function nameOf(id) { var a = actionOf(id); return a && typeof a.icon === "string" ? a.icon : ""; }
  function label(id) {
    var a = actionOf(id), tail = id.slice(id.indexOf(".") + 1);
    return nameOf(id) || (a && a.label ? a.label : tail.charAt(0).toUpperCase() + tail.slice(1));
  }
  function handled(id) { return !!window.hubKeys && window.hubKeys.has(id); }
  function run(id) { return !!window.hubKeys && window.hubKeys.run(id); }
  function mode() { return window.hubKeys ? window.hubKeys.mode() : null; }
  // A keyboard.* run gives the focus back to the page's layer, or Space would press again.
  function press(id) {
    var cursor = window.hubTextCursor;
    run(id);
    if (id.indexOf("keyboard.") === 0 && cursor && typeof cursor.focusLayer === "function") { cursor.focusLayer(); }
  }
  // An action naming no page and only contexts is hidden while its mode is not on.
  function outOfMode(id) {
    var a = actionOf(id), pages = a && Array.isArray(a.pages) ? a.pages : [], contexts = a && Array.isArray(a.contexts) ? a.contexts : [];
    return !!a && pages.length === 0 && contexts.length > 0 && contexts.indexOf(mode()) === -1;
  }
  function tabOf(id) {
    var a = actionOf(id);
    if (typeof id === "string" && id.indexOf("bar.") === 0) { return "view"; }
    return a && TAB_OF[a.group] ? TAB_OF[a.group] : "view";
  }

  // --- the tabs and their visibility ----------------------------------------------------------------------------

  function elementShown(element) { return !!element && document.contains(element) && !element.hidden; }
  function shown(name) {
    if (ALWAYS.indexOf(name) !== -1) { return true; }
    return elementShown(S.elements[name]) || (S.entries[name] || []).length > 0;
  }
  function showTab(name) {
    var tab = S.tabs[name];
    if (!tab) { return; }
    tab.hidden = !shown(name);
    if (tab.hidden && S.open && S.open.name === name) { closeTab(); }
    rowStarts();
  }
  function watch(name, element) {
    unwatch(name);
    S.elements[name] = element;
    S.observers[name] = new window.MutationObserver(function () { showTab(name); });
    S.observers[name].observe(element, { attributes: true, attributeFilter: ["hidden"] });
  }
  function unwatch(name) {
    if (S.observers[name]) { S.observers[name].disconnect(); }
    delete S.observers[name];
    delete S.elements[name];
  }
  function learn(name) {
    var section = S.sections[name], found = null, known = S.elements[name];
    Array.prototype.forEach.call(section ? section.children : [], function (child) {
      if (child.classList.contains("hub-bar-adopted")) { found = child; }
    });
    if (found && found !== known) { watch(name, found); } else if (!found && known && !document.contains(known)) { unwatch(name); }
    showTab(name);
  }
  function addTab(name, title) {
    var tab = make("button", { type: "button", id: "hubBarTab-" + name, "class": "hub-action hub-bar-tab", "data-hub-tab": name,
      "aria-haspopup": "true", "aria-expanded": "false" }, title);
    tab.addEventListener("click", function () { if (S.open && S.open.name === name) { closeTab(); } else { openTab(name); } });
    S.row1.appendChild(tab);
    S.tabs[name] = tab;
    S.titles[name] = title;
    tab.hidden = !shown(name);
    return tab;
  }
  function section(name, title) {
    if (typeof name !== "string" || !name || !S.row2) { return S.sections[name] || null; }
    if (S.sections[name]) { return S.sections[name]; }
    if (!S.tabs[name]) { addTab(name, typeof title === "string" && title ? title : name); }
    var made = make("div", { "class": "hub-bar-feature", "data-hub-section": name });
    S.row2.appendChild(made);
    if (S.resize) { S.resize.observe(made); }
    S.sections[name] = made;
    S.entries[name] = S.entries[name] || [];
    new window.MutationObserver(function () { learn(name); }).observe(made, { childList: true });
    return made;
  }

  // --- the dropdown ---------------------------------------------------------------------------------------------

  function closeOthers() {
    if (window.hubFrame && window.hubFrame.isOpen("barmore")) { window.hubFrame.close("barmore"); }
    if (window.hubBarMenu && window.hubBarMenu.isOpen()) { window.hubBarMenu.close(); }
    if (window.hubPages && window.hubPages.isOpen()) { window.hubPages.toggle(); }
  }
  function closeRule(event) {
    var mount = event.currentTarget, button = event.target && event.target.closest ? event.target.closest("button") : null;
    if (!button || !mount.contains(button)) { return; }
    if (button.hasAttribute("aria-pressed") && !button.hasAttribute("data-hub-choice")) { return; }
    window.setTimeout(function () { if (S.open && S.open.mount === mount) { closeTab(); } }, 0);
  }
  function openDrop(name) {
    var tab = S.tabs[name], home = S.sections[name], element = S.elements[name], record;
    if (!window.hubFrame || !tab || !home) { return false; }
    closeOthers();
    record = { name: name, mount: make("div", { "class": "hub-bar-sheet", "data-hub-sheet-of": name }), home: home,
      element: element && document.contains(element) ? element : null };
    if (record.element) { record.mount.appendChild(record.element); }
    if (name === "tools") { record.mount.appendChild(toolsBox()); }
    record.mount.appendChild(entriesBox(name));
    if (GEARS.indexOf(name) !== -1) { record.mount.appendChild(gearLine(name)); }
    record.mount.addEventListener("click", closeRule);
    S.open = record;
    window.hubFrame.open("barmore", { kind: "anchored", anchor: tab, side: "below", width: WIDTH, closeOutside: true, stored: false,
      title: S.titles[name] || name, mount: record.mount, onClose: function () { restore(record); } });
    tab.setAttribute("aria-expanded", "true");
    root().setAttribute("data-hub-tab-open", name);
    return true;
  }
  function restore(record) {
    var tab = S.tabs[record.name];
    if (record.element && record.element.parentNode === record.mount) { record.home.appendChild(record.element); }
    if (tab) { tab.setAttribute("aria-expanded", "false"); }
    if (S.open === record) { S.open = null; root().removeAttribute("data-hub-tab-open"); }
    rowStarts();
  }
  function closeTab() {
    var record = S.open;
    if (!record) { return false; }
    if (window.hubFrame && window.hubFrame.isOpen("barmore")) { window.hubFrame.close("barmore"); } else { restore(record); }
    return true;
  }
  function openName() { return S.open ? S.open.name : null; }
  function openTab(name) {
    if (!S.tabs[name] || !shown(name)) { return false; }
    if (minimised()) { minimise(false); }
    if (name === "file") {
      if (!window.hubPages || !byId("hubPagesButton")) { return false; }
      if (!window.hubPages.isOpen()) { closeOthers(); byId("hubPagesButton").click(); }
      return true;
    }
    if (name === "view") {
      if (!window.hubBarMenu) { return false; }
      if (!window.hubBarMenu.isOpen()) { closeOthers(); return window.hubBarMenu.open(); }
      return true;
    }
    if (S.open && S.open.name === name) { return true; }
    return openDrop(name);
  }

  // --- the Tools tab and the entries ----------------------------------------------------------------------------

  function entryButton(id, className) {
    var button = make("button", { type: "button", "class": "hub-action " + className, "data-hub-action": id }, label(id));
    button.hidden = outOfMode(id);
    button.addEventListener("click", function () { press(id); });
    return button;
  }
  function toolsBox() {
    var box = make("div", { id: "hubToolsTab" }), group = byId("editorModeButtons");
    if (group && group.classList.contains("hidden")) {
      box.appendChild(make("p", { "class": "hub-line" }, TOOLS_OFF));
      return box;
    }
    TOOLS.forEach(function (pair) {
      var vendored = byId(pair[1]), button = entryButton(pair[0], "hub-bar-entry");
      button.setAttribute("data-hub-choice", "");
      button.setAttribute("aria-pressed", String(!!vendored && vendored.classList.contains("toggled")));
      box.appendChild(button);
    });
    return box;
  }
  function groupEntries(name) {
    var all = S.actions(), element = S.elements[name], list = [];
    if (name === "keyboard") {
      Object.keys(all).forEach(function (id) {
        if (all[id].group !== "keyboard" || !nameOf(id) || !handled(id) || MOVES.indexOf(id) !== -1) { return; }
        if (element && element.querySelector("[data-hub-action=\"" + id + "\"]")) { return; }
        list.push(id);
      });
    }
    (EXTRA[name] || []).forEach(function (id) { if (handled(id) && list.indexOf(id) === -1) { list.push(id); } });
    return list;
  }
  function entriesBox(name) {
    var box = make("div", { "class": "hub-bar-entries" }), drawn = [];
    groupEntries(name).concat(S.entries[name] || []).forEach(function (id) {
      if (drawn.indexOf(id) !== -1) { return; }
      drawn.push(id);
      box.appendChild(entryButton(id, "hub-bar-entry"));
    });
    return box;
  }
  function pendingAt(tab, id) {
    var found = -1;
    S.pending.forEach(function (pair, at) { if (pair[0] === tab && pair[1] === id) { found = at; } });
    return found;
  }
  function addEntry(tab, id) {
    var box;
    S.entries[tab] = S.entries[tab] || [];
    S.entries[tab].push(id);
    section(tab, S.titles[tab] || tab);
    if (S.open && S.open.name === tab) {
      box = S.open.mount.querySelector(".hub-bar-entries");
      if (box) { box.appendChild(entryButton(id, "hub-bar-entry")); }
    }
    showTab(tab);
  }
  // The pairs deferred until the shortcuts answered; an id the answer does not know is dropped.
  function flush() {
    if (!S.answered || !S.row2) { return; }
    S.pending.splice(0).forEach(function (pair) { if (actionOf(pair[1])) { addEntry(pair[0], pair[1]); } });
  }
  function entry(tab, id) {
    if (typeof tab !== "string" || !tab || typeof id !== "string" || !id) { return false; }
    if ((S.entries[tab] || []).indexOf(id) !== -1 || pendingAt(tab, id) !== -1) { return false; }
    if (!S.answered) { S.pending.push([tab, id]); return true; }
    if (!actionOf(id)) { return false; }
    addEntry(tab, id);
    return true;
  }
  function dropEntry(tab, id) {
    var list = S.entries[tab] || [], at = list.indexOf(id), waiting = pendingAt(tab, id), button;
    if (waiting !== -1) { S.pending.splice(waiting, 1); return true; }
    if (at === -1) { return false; }
    list.splice(at, 1);
    if (S.open && S.open.name === tab) {
      button = S.open.mount.querySelector(".hub-bar-entries [data-hub-action=\"" + id + "\"]");
      if (button) { button.parentNode.removeChild(button); }
    }
    showTab(tab);
    return true;
  }

  // --- row 2's lines --------------------------------------------------------------------------------------------

  function refreshContexts() {
    var scope = S.open ? [S.row2, S.open.mount] : [S.row2];
    scope.forEach(function (box) {
      if (!box) { return; }
      Array.prototype.forEach.call(box.querySelectorAll(".hub-bar-entry"), function (button) {
        button.hidden = outOfMode(button.getAttribute("data-hub-action"));
      });
    });
  }
  // The first shown section of each line carries data-hub-row-start (no line before it).
  function rowStarts() {
    var previous = null;
    if (!S.row2) { return; }
    Array.prototype.forEach.call(S.row2.children, function (child) {
      var first = child.offsetParent !== null && (!previous || child.offsetTop !== previous.offsetTop);
      if (first && !child.hasAttribute("data-hub-row-start")) { child.setAttribute("data-hub-row-start", ""); }
      if (!first && child.hasAttribute("data-hub-row-start")) { child.removeAttribute("data-hub-row-start"); }
      if (child.offsetParent !== null) { previous = child; }
    });
  }

  // --- the gear line: the Settings window -----------------------------------------------------------------------

  function gearLine() {
    var line = make("div", { "class": "hub-bar-gear-row" });
    var gear = make("button", { type: "button", "class": "hub-action hub-bar-gear", "data-hub-action": "settings.open",
      "aria-label": SETTINGS, title: SETTINGS }, SETTINGS);
    gear.addEventListener("click", function (event) {
      var settings = window.pemacsSettings;
      event.stopPropagation();
      closeTab();
      if (settings && typeof settings.open === "function") { settings.open(); } else { run("settings.open"); }
    });
    line.appendChild(gear);
    return line;
  }

  // --- minimise and reopen --------------------------------------------------------------------------------------

  function minimised() { return root().getAttribute("data-hub-bar") === "min"; }
  function minimise(on) {
    var want = !!on, container = byId("viewerContainer"), scroll = container ? container.scrollTop : 0;
    if (want && mode() === "keyboard") { hub.say(STAYS, "refused"); return false; }
    if (want === minimised()) { return true; }
    var focused = document.activeElement;
    if (want) { closeOthers(); } else { closeTab(); }
    if (want) { root().setAttribute("data-hub-bar", "min"); } else { root().removeAttribute("data-hub-bar"); }
    if (S.openButton) { S.openButton.hidden = !want; }
    S.measure();
    window.dispatchEvent(new Event("resize"));
    if (focused && (focused === S.minimise || focused === S.openButton)) { (want ? S.openButton : S.minimise).focus(); }
    if (container) { container.scrollTop = scroll; }
    return true;
  }
  function toggleButton(id, sign, words) {
    var button = make("button", { type: "button", id: id, "class": "hub-action", "aria-label": words, title: words, "data-hub-action": "bar.toggle" }, sign);
    button.addEventListener("click", function () { run("bar.toggle"); });
    return button;
  }
  function focusFind() { var input = byId("findInput"); if (input) { input.select(); input.focus(); } }
  function fileMark() {
    var open = !!S.tabs.file && S.tabs.file.getAttribute("aria-expanded") === "true";
    if (open) { root().setAttribute("data-hub-tab-open", "file"); } else if (root().getAttribute("data-hub-tab-open") === "file") { root().removeAttribute("data-hub-tab-open"); }
  }
  function watchers() {
    var findbar = byId("findbar");
    new window.MutationObserver(function () {
      if (root().getAttribute("data-hub-mode") === "keyboard" && minimised()) { minimise(false); }
      refreshContexts();
    }).observe(root(), { attributes: true, attributeFilter: ["data-hub-mode"] });
    if (findbar) {
      new window.MutationObserver(function () {
        if (!findbar.classList.contains("hidden") && minimised()) { minimise(false); focusFind(); }
      }).observe(findbar, { attributes: true, attributeFilter: ["class"] });
    }
    if (typeof window.ResizeObserver === "function") {
      S.resize = new window.ResizeObserver(rowStarts);
      S.resize.observe(S.row2);
      Object.keys(S.sections).forEach(function (name) { S.resize.observe(S.sections[name]); });
    }
    if (S.tabs.file) { new window.MutationObserver(fileMark).observe(S.tabs.file, { attributes: true, attributeFilter: ["aria-expanded"] }); }
    window.addEventListener("resize", rowStarts);
  }

  // --- the build ------------------------------------------------------------------------------------------------

  function attach(parts) {
    if (S.row1 || !parts || !parts.bar || !parts.row1 || !parts.row2) { return false; }
    S.bar = parts.bar; S.row1 = parts.row1; S.row2 = parts.row2;
    if (typeof parts.actions === "function") { S.actions = parts.actions; }
    if (typeof parts.measure === "function") { S.measure = parts.measure; }
    S.tabs.file = byId("hubPagesButton");
    S.tabs.view = byId("hubGear");
    TABS.forEach(function (pair) { S.titles[pair[0]] = pair[1]; if (!S.tabs[pair[0]]) { addTab(pair[0], pair[1]); } });
    S.minimise = toggleButton("hubBarMinimise", "▴", MINIMISE);
    S.bar.insertBefore(S.minimise, S.row2);
    S.openButton = toggleButton("hubBarOpen", "▾", SHOW);
    S.openButton.hidden = true;
    document.body.appendChild(S.openButton);
    TABS.forEach(function (pair) { section(pair[0], pair[1]); });
    watchers();
    if (window.hubPages && typeof window.hubPages.onOpen === "function") {
      window.hubPages.onOpen(function () { closeTab(); if (window.hubBarMenu && window.hubBarMenu.isOpen()) { window.hubBarMenu.close(); } });
    }
    if (window.hubKeys) {
      window.hubKeys.on("bar.toggle", function () { return minimise(!minimised()) || true; });
      window.hubKeys.ready(function () { S.answered = true; flush(); });
    }
    return true;
  }

  window.hubBarTabs = Object.freeze({
    attach: attach,
    section: section,
    openTab: openTab,
    closeTab: closeTab,
    openName: openName,
    entry: entry,
    dropEntry: dropEntry,
    minimise: minimise,
    minimised: minimised,
    tabOf: tabOf,
    gearLine: gearLine
  });
}());
