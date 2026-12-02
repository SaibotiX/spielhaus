// rooms/hub2/www/pemacs/hub-keys.js — how the Shortcuts page reads a pressed key
// and who holds it. Loaded by the Shortcuts page (app/pemacs/shortcutpage.py); it acts only on
// a page with a [data-keys] attribute, the Shortcuts page's Try a key
// (the JSON of shortcuts.page_json(db, "all")), and does nothing anywhere
// else. Pemacs has its own registry (www/pemacs/pemacs-keys.js).
// `window.hubKeys` (frozen): describe(eventLike) (the written form of a
// pressed key, "Ctrl+Alt+Shift+Key", or null), ready(fn) (fn(answer), or
// fn(null) when the table could not be read), loaded() and
// holders(scope, written) (the actions holding a key in a page, from each
// action's `pages`, or in a mode, from its `contexts`, in the table's
// order). Try a key and the key fields are hub-keytry.js's.
// No markup, no listener. Plain ES2017, no optional chaining.

(function () {
  "use strict";

  var IGNORED = ["Control", "Shift", "Alt", "Meta", "AltGraph", "CapsLock",
    "Dead", "Unidentified", "Process"];
  var NAMED = { Escape: "Esc", Esc: "Esc", Enter: "Enter", Tab: "Tab",
    Backspace: "Backspace", Delete: "Delete", Insert: "Insert",
    ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right",
    Home: "Home", End: "End", PageUp: "PgUp", PageDown: "PgDn" };

  var number;
  for (number = 1; number <= 12; number += 1) {
    NAMED["F" + number] = "F" + number;
  }

  function has(object, name) {
    return Object.prototype.hasOwnProperty.call(object, name);
  }

  // --- the read form (the written form of a pressed key) ------------------

  function isLetter(text) {
    return Array.from(text).length === 1
      && text.toLowerCase() !== text.toUpperCase();
  }

  // A letter in the written case: upper case, or lower case when its upper
  // case is longer than one character (the ligature ﬁ).
  function letterCase(text) {
    var upper = text.toUpperCase();
    return Array.from(upper).length === 1 ? upper : text.toLowerCase();
  }

  function written(ctrl, alt, shift, base) {
    return (ctrl ? "Ctrl+" : "") + (alt ? "Alt+" : "")
      + (shift ? "Shift+" : "") + base;
  }

  // The written form of a key event or of a plain object {key, code,
  // ctrlKey, metaKey, altKey, shiftKey, altGraph}, or null.
  function describe(e) {
    if (!e || typeof e.key !== "string" || e.isComposing
        || IGNORED.indexOf(e.key) !== -1) {
      return null;
    }
    var name = e.key;
    var code = typeof e.code === "string" ? e.code : "";
    var altGraph = typeof e.getModifierState === "function"
      ? !!e.getModifierState("AltGraph") : !!e.altGraph;
    var ctrl = !altGraph && !!(e.ctrlKey || e.metaKey);
    var alt = !altGraph && !!e.altKey;
    var shift = !!e.shiftKey;
    var digit = /^(?:Digit|Numpad)([0-9])$/.exec(code);
    var keyCode = /^Key([A-Z])$/.exec(code);
    var single = Array.from(name).length === 1;
    // A pad key is a digit only while it types one (NumLock off: End, PgDn).
    if (!altGraph && digit && (code.charAt(0) === "D" ? !isLetter(name)
        : /^[0-9]$/.test(name))) {
      return written(ctrl, alt, shift, digit[1]);
    }
    if (alt && keyCode && single && !/^[A-Za-z]$/.test(name)) {
      return written(ctrl, alt, shift, keyCode[1]);
    }
    if (isLetter(name)) { return written(ctrl, alt, shift, letterCase(name)); }
    if (name === " ") { return written(ctrl, alt, shift, "Space"); }
    if (single && !/^[\u0000-\u001f\u007f]$/.test(name)) {
      return written(ctrl, alt, false, name === "+" ? "Plus" : name);
    }
    if (has(NAMED, name)) {
      return written(ctrl, alt, shift, NAMED[name]);
    }
    return null;
  }

  // --- the table ------------------------------------------------------------

  var holder = document.querySelector("[data-keys]");
  if (!holder) { return; }
  var data = null;
  try {
    data = JSON.parse(holder.getAttribute("data-keys"));
  } catch (error) {
    data = null;
  }

  var state = { answer: null, maps: {} };

  function named(action) {
    return !!action && typeof action.id === "string";
  }

  // Every scope's map from a written key to the actions holding it, in
  // the table's order: a page from an action's `pages`, a mode from its
  // `contexts`.
  function settle(answer) {
    if (!answer || answer.v !== 1 || !Array.isArray(answer.actions)) {
      return;
    }
    state.answer = answer;
    answer.actions.filter(named).forEach(function (action) {
      var scopes = [].concat(Array.isArray(action.pages) ? action.pages : [],
        Array.isArray(action.contexts) ? action.contexts : []);
      scopes.forEach(function (scope) {
        if (!has(state.maps, scope)) { state.maps[scope] = {}; }
        var map = state.maps[scope];
        (Array.isArray(action.keys) ? action.keys : []).forEach(function (k) {
          if (!has(map, k)) { map[k] = []; }
          if (map[k].indexOf(action) === -1) { map[k].push(action); }
        });
      });
    });
  }

  // The actions holding `written` in `scope` (a page or a mode).
  function holders(scope, written) {
    var map = has(state.maps, scope) ? state.maps[scope] : {};
    return has(map, written) ? map[written].slice() : [];
  }

  function ready(fn) {
    if (typeof fn !== "function") { return; }
    try {
      fn(state.answer);
    } catch (error) {
      // A caller's failure stays its own.
    }
  }

  function loaded() {
    return state.answer !== null;
  }

  settle(data);

  window.hubKeys = Object.freeze({
    describe: describe,
    ready: ready,
    loaded: loaded,
    holders: holders
  });
}());
