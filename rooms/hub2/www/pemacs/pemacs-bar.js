// rooms/hub2/www/pemacs/pemacs-bar.js — the one bar of the viewer page: two rows in the vendored right group.
// The eleven rare vendored buttons are always hidden
//   (pemacs-bar.css) and listed in View; a page without a document id (local backend) gets its bar too.
// At DOMContentLoaded it builds div#hubBar first in #toolbarViewerRight: row 1 div.hub-bar-tabs (Back, Undo, Redo,
//   Save, File #hubPagesButton as the tab "file", View #hubGear) and row 2 div.hub-bar-row2; hubBarTabs.attach adds
//   the other tabs, their sections and minimise. add/adopt put a feature's element into its tab's section (the ids
//   of `keep` marked data-hub-keep for row 2); #hubBoxesBar is adopted into "boxes" when it appears after
//   #toolbarContainer (a MutationObserver on its parent). The measured top: a ResizeObserver on #toolbarViewer
//   writes --hub-top and --toolbar-height on <html>.
// window.hubBar (frozen): add(name, element, options), remove(name), has(name), adopt(element, name, options), top(),
//   openFold(formId), name(id) (the action's bar name), and entry, dropEntry, openTab, minimise, minimised
//   (forwarded to hubBarTabs at call time).
// Reads: hubViewer, hubKeys (ready: the actions), hubBarTabs, hubBarMenu, hubPages. createElement, textContent; ES2017.
(function () {
  "use strict";

  var hub = window.hubViewer;
  if (!hub) { return; }

  var ROW1 = ["hubBack", "hubUndo", "hubRedo", "hubSave", "hubPagesButton"];
  var BOXES = { keep: ["hubBoxClose", "hubBoxCancelShape"] };
  var state = { bar: null, row1: null, row2: null, gear: null, sections: {}, actions: {}, top: 0, missing: [],
    watching: false };

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function byId(id) { return document.getElementById(id); }
  function inside(element, id) { return element.id === id ? element : element.querySelector("[id=\"" + id + "\"]"); }
  function tabs() { return window.hubBarTabs || null; }

  // --- the measured top -----------------------------------------------------------------------------------------

  function measure() {
    var container = byId("toolbarContainer");
    if (!container) { return; }
    var h = Math.ceil(container.getBoundingClientRect().bottom);
    if (h < 0 || h === state.top) { return; }
    state.top = h;
    document.documentElement.style.setProperty("--hub-top", h + "px");
    document.documentElement.style.setProperty("--toolbar-height", h + "px");
  }
  function watchTop() {
    var content = byId("toolbarViewer");
    state.watching = true;
    measure();
    if (content && typeof window.ResizeObserver === "function") { new window.ResizeObserver(measure).observe(content); }
    window.addEventListener("resize", measure);
  }

  function barName(id) { var a = state.actions[id]; return a && typeof a.icon === "string" ? a.icon : ""; }
  function onAnswer(answer) {
    state.actions = {};
    if (answer && Array.isArray(answer.actions)) {
      answer.actions.forEach(function (a) { if (a && typeof a.id === "string") { state.actions[a.id] = a; } });
    }
  }

  // --- the sections ---------------------------------------------------------------------------------------------

  function mark(element, keep) {
    var list = Array.isArray(keep) ? keep : [];
    if (keep && !Array.isArray(keep) && typeof keep === "object") {
      Object.keys(keep).forEach(function (mode) { list = list.concat(Array.isArray(keep[mode]) ? keep[mode] : []); });
    }
    list.forEach(function (id) {
      var child = typeof id === "string" ? (byId(id) || inside(element, id)) : null;
      if (child && element.contains(child)) { child.setAttribute("data-hub-keep", ""); } else { state.missing.push(id); }
    });
  }
  function adopt(element, name, options) {
    var title = options && typeof options.title === "string" ? options.title : name, section;
    if (!state.bar || !tabs() || !element || typeof name !== "string" || state.sections[name]) { return null; }
    section = tabs().section(name, title);
    if (!section) { return null; }
    element.classList.add("hub-bar-adopted");
    mark(element, options ? options.keep : null);
    section.appendChild(element);
    state.sections[name] = { name: name, title: title, element: element, section: section };
    return section;
  }
  function add(name, element, options) { return adopt(element, name, options); }
  function remove(name) {
    var record = state.sections[name];
    if (!record) { return false; }
    if (tabs() && tabs().openName() === name) { tabs().closeTab(); }
    record.element.classList.remove("hub-bar-adopted");
    if (record.element.parentNode) { record.element.parentNode.removeChild(record.element); }
    delete state.sections[name];
    return true;
  }
  function has(name) { return !!state.sections[name]; }

  function adoptBoxes() {
    var boxes = byId("hubBoxesBar");
    if (boxes && !has("boxes")) { adopt(boxes, "boxes", BOXES); }
  }
  function watchBoxes() {
    var container = byId("toolbarContainer"), parent = container ? container.parentNode : null;
    adoptBoxes();
    if (parent && typeof window.MutationObserver === "function") {
      new window.MutationObserver(adoptBoxes).observe(parent, { childList: true });
    }
  }

  // --- a File menu fold -----------------------------------------------------------------------------------------

  function wait(test, tries) {
    return new Promise(function (resolve) {
      (function look(left) {
        if (test()) { resolve(true); } else if (left <= 0) { resolve(false); } else { window.setTimeout(function () { look(left - 1); }, 50); }
      }(tries));
    });
  }
  function openFold(formId) {
    var pages = window.hubPages, form = pages ? pages.element(formId) : null, button = byId("hubPagesButton");
    var details = form ? form.closest("details") : null;
    if (!details || !button) { return Promise.resolve(false); }
    if (!pages.isOpen()) { button.click(); }
    return wait(function () { return pages.isOpen(); }, 40).then(function (shown) {
      if (!shown) { return false; }
      details.open = true;
      details.scrollIntoView({ block: "nearest" });
      if (details.firstChild && details.firstChild.focus) { details.firstChild.focus(); }
      return true;
    });
  }

  // --- the bar --------------------------------------------------------------------------------------------------

  function build() {
    var right = byId("toolbarViewerRight"), save = byId("hubSave"), file;
    if (byId("toolbarContainer") && !state.watching) { watchTop(); }
    if (!right || !save || byId("hubBar")) { return; }
    state.bar = make("div", { id: "hubBar", "class": "hub-bar" });
    state.row1 = make("div", { "class": "hub-bar-tabs" });
    ROW1.forEach(function (id) { var element = byId(id); if (element) { state.row1.appendChild(element); } });
    file = byId("hubPagesButton");
    if (file) { file.classList.add("hub-bar-tab"); file.setAttribute("data-hub-tab", "file"); file.setAttribute("aria-haspopup", "true"); }
    state.gear = make("button", { type: "button", id: "hubGear", "class": "hub-action hub-bar-tab", "data-hub-tab": "view",
      "aria-label": "View", title: "View", "aria-haspopup": "true", "aria-expanded": "false" }, "View");
    state.gear.addEventListener("click", function () {
      var menu = window.hubBarMenu;
      if (!menu) { return; }
      if (menu.isOpen()) { menu.close(); } else { menu.open(); }
    });
    state.row1.appendChild(state.gear);
    state.row2 = make("div", { "class": "hub-bar-row2" });
    state.bar.appendChild(state.row1);
    state.bar.appendChild(state.row2);
    right.insertBefore(state.bar, right.firstChild);
    if (window.hubKeys) { window.hubKeys.ready(onAnswer); }
    if (tabs()) {
      tabs().attach({ bar: state.bar, row1: state.row1, row2: state.row2, actions: function () { return state.actions; },
        measure: measure });
    }
    watchBoxes();
  }

  window.hubBar = Object.freeze({
    add: add,
    remove: remove,
    has: has,
    adopt: adopt,
    top: function () { return state.top; },
    openFold: openFold,
    name: barName,
    entry: function (tab, id) { return !!tabs() && tabs().entry(tab, id); },
    dropEntry: function (tab, id) { return !!tabs() && tabs().dropEntry(tab, id); },
    openTab: function (name, options) { return !!tabs() && tabs().openTab(name, options); },
    minimise: function (on) { return !!tabs() && tabs().minimise(on); },
    minimised: function () { return !!tabs() && tabs().minimised(); }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", build);
  } else {
    build();
  }
}());
