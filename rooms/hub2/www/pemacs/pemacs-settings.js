// rooms/hub2/www/pemacs/pemacs-settings.js — the Settings window (frame float "settings", title "Settings").
// Groups and choices (segmented buttons, aria-pressed): Boxes: Opens With (One Tap · Two Taps), See-Through (On ·
//   Off), Chart Key (Over · Beside); Keyboard: Edit Tools in Keyboard Mode (On · Off); Windows: New Windows as Tabs
//   (On · Off).
// The object: {open, outlines, beside, keyboard_with_edit, frame_tabs}. It is read once
//   (pemacsStore.settings.get, after the shortcuts settled), applied, and saved whole at every change
//   (pemacsStore.settings.save; one save in flight, the latest waits; a refusal shows "Not saved: …" in the window).
//   Nothing is saved until a get succeeded: set() refuses with "Not saved: the settings did not load." (opening the
//   window asks again).
// Applying calls, each when present at call time: hubBoxes.applySettings(object), hubFrameTabs.apply(object).
// window.pemacsSettings (frozen): open(), close(), isOpen(), get() (a copy), set(patch) -> Promise, ready(fn).
// Registers the action settings.open (hubKeys.on). createElement and textContent only; ES2017.

(function () {
  "use strict";

  var NAME = "settings";
  var GROUPS = [
    ["Boxes", [["open", "Opens With", [["one", "One Tap"], ["two", "Two Taps"]]],
      ["outlines", "See-Through", [[true, "On"], [false, "Off"]]],
      ["beside", "Chart Key", [[false, "Over"], [true, "Beside"]]]]],
    ["Keyboard", [["keyboard_with_edit", "Edit Tools in Keyboard Mode", [[true, "On"], [false, "Off"]]]]],
    ["Windows", [["frame_tabs", "New Windows as Tabs", [[true, "On"], [false, "Off"]]]]]
  ];
  var S = { values: null, loaded: false, good: false, waiting: [], mount: null, buttons: [], busy: false, queued: false };
  var UNLOADED = "Not saved: the settings did not load.";

  function store() { return window.pemacsStore; }
  function frame() { return window.hubFrame; }
  function copy(value) { return JSON.parse(JSON.stringify(value)); }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function values() { return S.values || copy(store().settings.DEFAULTS); }
  function line(text, refused) {
    if (S.mount && frame()) { frame().line(S.mount, text, refused === true); }
  }

  // --- applying -------------------------------------------------------------------------------------------------

  function call(name, method, value) {
    var object = window[name];
    if (!object || typeof object[method] !== "function") { return; }
    try { object[method](copy(value)); } catch (error) { return; }
  }
  function apply() {
    var now = values();
    call("hubBoxes", "applySettings", now);
    call("hubFrameTabs", "apply", now);
    paint();
  }

  // --- saving ---------------------------------------------------------------------------------------------------

  function save() {
    if (S.busy) { S.queued = true; return Promise.resolve(false); }
    S.busy = true;
    return store().settings.save(values()).then(function (saved) {
      if (!S.queued) { S.values = saved; }
      line("");
      return true;
    }, function (error) {
      line("Not saved: " + (error && error.sentence ? error.sentence : "try again."), true);
      return false;
    }).then(function (ok) {
      S.busy = false;
      if (S.queued) { S.queued = false; return save(); }
      return ok;
    });
  }
  function set(patch) {
    var next = values();
    if (!patch || typeof patch !== "object") { return Promise.resolve(false); }
    if (!S.good) {                  // the controls keep what they show
      line(UNLOADED, true);
      if (!isOpen() && window.hubBoxes) { window.hubBoxes.say(UNLOADED, "refused"); }
      return Promise.resolve(false);
    }
    Object.keys(patch).forEach(function (key) { if (Object.prototype.hasOwnProperty.call(next, key)) { next[key] = patch[key]; } });
    S.values = next;
    apply();
    return save();
  }

  // --- the window -----------------------------------------------------------------------------------------------

  function paint() {
    var now = values();
    S.buttons.forEach(function (pair) {
      pair[0].setAttribute("aria-pressed", String(now[pair[1]] === pair[2]));
    });
  }
  function choice(parent, key, title, options) {
    var id = "pemacsSetting-" + key, row = make("div", { "class": "pemacs-row" });
    var group = make("div", { "class": "pemacs-choice", role: "group", "aria-labelledby": id });
    row.appendChild(make("span", { id: id, "class": "pemacs-label" }, title));
    options.forEach(function (option) {
      var button = make("button", { type: "button", "aria-pressed": "false" }, option[1]);
      button.addEventListener("click", function () {
        var patch = {};
        patch[key] = option[0];
        set(patch);
      });
      S.buttons.push([button, key, option[0]]);
      group.appendChild(button);
    });
    row.appendChild(group);
    parent.appendChild(row);
  }
  function build() {
    var mount = make("div", { id: "pemacsSettings", "class": "pemacs-settings pemacs-form" });
    GROUPS.forEach(function (group) {
      var part = make("section", { "class": "pemacs-group" });
      part.appendChild(make("h3", { "class": "pemacs-group-title" }, group[0]));
      group[1].forEach(function (item) { choice(part, item[0], item[1], item[2]); });
      mount.appendChild(part);
    });
    return mount;
  }
  function isOpen() { return !!frame() && frame().isOpen(NAME); }
  function open() {
    if (!frame()) { return false; }
    if (!S.mount) { S.mount = build(); }
    paint();
    frame().open(NAME, { kind: "float", title: "Settings", mount: S.mount, float: { w: 30 } });
    if (!S.loaded) { line("Loading…"); } else if (!S.good) { again(); }
    return true;
  }
  function again() {                // the first get failed: asked once more when the window opens
    store().settings.get().then(function (got) {
      if (S.good) { return; }
      S.values = got; S.good = true; line(""); apply();
    }, function () { line(UNLOADED, true); });
  }
  function close() { if (isOpen()) { frame().close(NAME); } }

  // --- start ----------------------------------------------------------------------------------------------------

  function keysSettled() {
    return new Promise(function (resolve) {
      if (window.hubKeys) { window.hubKeys.ready(function () { resolve(); }); } else { resolve(); }
    });
  }
  function start() {
    var asked = store().settings.get();
    Promise.all([asked, keysSettled()]).then(function (both) {
      S.values = both[0]; S.good = true;
    }, function () {
      S.values = null;
    }).then(function () {
      S.loaded = true;
      line("");
      apply();
      S.waiting.splice(0).forEach(function (fn) { try { fn(values()); } catch (error) { return; } });
    });
  }
  function ready(fn) {
    if (typeof fn !== "function") { return; }
    if (S.loaded) { fn(values()); } else { S.waiting.push(fn); }
  }

  window.pemacsSettings = Object.freeze({
    open: open,
    close: close,
    isOpen: isOpen,
    get: function () { return copy(values()); },
    set: set,
    ready: ready
  });

  if (window.hubKeys) { window.hubKeys.on("settings.open", function () { return open(); }); }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
}());
