// rooms/hub2/www/pemacs/pemacs-keymodes.js — the modes of the viewer's keys and the run of an action by id.
// One known mode, "keyboard".
// window.hubKeyModes (frozen): set(name|null) (html[data-hub-mode] follows), active(), names(), run(id, handler)
//   (calls the handler hubKeys hands over with an event-like object of type "run"; true when it was taken).
// hubKeys.mode() and hubKeys.run() delegate here. Reads window.hubKeys at load (nothing without it). ES2017.

(function () {
  "use strict";

  if (!window.hubKeys) { return; }

  // shortcuttable.CONTEXTS, in its order.
  var NAMES = ["keyboard"];
  var ATTRIBUTE = "data-hub-mode";
  var current = null;

  function set(name) {
    if (name !== null && NAMES.indexOf(name) === -1) { return current; }
    current = name;
    var root = document.documentElement;
    if (current === null) {
      root.removeAttribute(ATTRIBUTE);
    } else {
      root.setAttribute(ATTRIBUTE, current);
    }
    return current;
  }

  function active() {
    return current;
  }

  function names() {
    return NAMES.slice();
  }

  function nothing() {
    // An event-like object's no-op: nothing to stop for a run.
  }

  function run(id, handler) {
    if (typeof handler !== "function") { return false; }
    var result;
    try {
      result = handler({ type: "run", id: String(id), repeat: false,
        preventDefault: nothing, stopImmediatePropagation: nothing });
    } catch (error) {
      return false;
    }
    return result !== false;
  }

  window.hubKeyModes = Object.freeze({
    set: set,
    active: active,
    names: names,
    run: run
  });
}());
