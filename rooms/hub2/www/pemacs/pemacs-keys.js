// rooms/hub2/www/pemacs/pemacs-keys.js — the viewer's shortcuts: how a key is read, which action it starts and when.
// The viewer page only; the table comes from pemacsStore.shortcuts(), actions the table lacks
//   are added from pemacsDefaults (settings.open in the hub); Ctrl+O is stopped in the hub backend only.
// The table settles at DOMContentLoaded at the earliest (pemacs-defaults.js loads late). Maps: `viewer` from each
//   action's pages, `keyboard` from its contexts. The dispatcher: one capture keydown on window: the active mode's map
//   first, the page's second; a panel's action only inside a .hub-panel; in a field only keys with Ctrl or Alt of an
//   action that works in fields; Space and Enter never on a button, link or summary; a held key once unless it
//   repeats; an action nobody registered is skipped. Ctrl+S never reaches the viewer's download.
// Registered here: the five tool keys (each clicks its vendored button) and save (hubViewer.save()).
// window.hubKeys (frozen): describe(eventLike), on(id, handler), has(id), keysOf(id), list(), ready(fn), loaded(),
//   holders(scope, written), mode(name|null), run(id) (the last two delegate to hubKeyModes).
// Reads: pemacsStore (backend, shortcuts), pemacsDefaults, hubViewer, hubKeyModes. textContent only; ES2017.

(function () {
  "use strict";

  var IGNORED = ["Control", "Shift", "Alt", "Meta", "AltGraph", "CapsLock",
    "Dead", "Unidentified", "Process"];
  var NAMED = { Escape: "Esc", Esc: "Esc", Enter: "Enter", Tab: "Tab",
    Backspace: "Backspace", Delete: "Delete", Insert: "Insert",
    ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right",
    Home: "Home", End: "End", PageUp: "PgUp", PageDown: "PgDn" };
  var FIELD_FREE = ["button", "checkbox", "radio", "range", "color", "file",
    "submit", "reset", "image"];
  var PRESSABLE = ["BUTTON", "A", "SUMMARY"];
  var TOOLS = { "tool.text": "editorFreeTextButton",
    "tool.highlight": "editorHighlightButton",
    "tool.draw": "editorInkButton", "tool.picture": "editorStampButton",
    "tool.comment": "editorCommentButton" };
  // The maps settle() builds: the pages from `pages`, the modes from
  // `contexts` (shortcuttable.PAGES and CONTEXTS).
  var PAGES = ["viewer"];
  var MODES = ["keyboard"];
  var LOCAL = !!window.pemacsStore && window.pemacsStore.backend() === "local";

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

  function withCtrlOrAlt(text) {
    return /^(?:Ctrl|Alt)\+./.test(text);
  }

  // --- the page and its table ---------------------------------------------

  if (!window.hubViewer || !window.pemacsStore) { return; }
  var PAGE = "viewer";

  var state = { settled: false, answer: null, waiting: [], handlers: {},
    actions: [], maps: {} };

  function usable(answer) {
    return !!answer && answer.v === 1 && Array.isArray(answer.actions);
  }

  function named(action) {
    return !!action && typeof action.id === "string";
  }

  // A map from a written key to the actions holding it in `scope`, in the
  // table's order; `member` is "pages" for a page, "contexts" for a mode.
  function mapOf(actions, scope, member) {
    var map = {};
    actions.forEach(function (action) {
      var scopes = Array.isArray(action[member]) ? action[member] : [];
      if (scopes.indexOf(scope) === -1) { return; }
      (Array.isArray(action.keys) ? action.keys : []).forEach(function (k) {
        if (!has(map, k)) { map[k] = []; }
        map[k].push(action);
      });
    });
    return map;
  }

  // The defaults' actions the answer lacks (a hub table without settings.open), appended in their order.
  function withDefaults(answer) {
    var given = window.pemacsDefaults && window.pemacsDefaults.shortcuts ? window.pemacsDefaults.shortcuts : null;
    if (!usable(answer) || !usable(given) || answer === given) { return answer; }
    var known = {};
    answer.actions.forEach(function (action) { if (named(action)) { known[action.id] = true; } });
    given.actions.forEach(function (action) {
      if (named(action) && !known[action.id]) { answer.actions.push(JSON.parse(JSON.stringify(action))); }
    });
    if (!Array.isArray(answer.groups)) { answer.groups = given.groups; }
    return answer;
  }

  function settle(answer) {
    if (state.settled) { return; }
    state.settled = true;
    answer = withDefaults(answer);
    if (usable(answer)) {
      state.answer = answer;
      state.actions = answer.actions.filter(named);
      var kept = Array.isArray(answer.kept) ? answer.kept.filter(named) : [];
      PAGES.forEach(function (page) {
        state.maps[page] = mapOf(state.actions, page, "pages");
      });
      MODES.forEach(function (mode) {
        state.maps[mode] = mapOf(state.actions.concat(kept), mode,
          "contexts");
      });
    }
    state.waiting.splice(0).forEach(call);
  }

  // The actions holding `written` in `scope` (a page or a mode).
  function holders(scope, written) {
    var map = has(state.maps, scope) ? state.maps[scope] : {};
    return has(map, written) ? map[written].slice() : [];
  }

  function call(fn) {
    try {
      fn(state.answer);
    } catch (error) {
      // One caller's failure never stops the others.
    }
  }

  function ready(fn) {
    if (typeof fn !== "function") { return; }
    if (state.settled) {
      call(fn);
    } else {
      state.waiting.push(fn);
    }
  }

  function loaded() {
    return state.answer !== null;
  }

  function on(id, handler) {
    if (typeof id === "string" && typeof handler === "function") {
      state.handlers[id] = handler;
    }
  }

  // handles(id): a handler stands for the id (its hook), exported as hubKeys.has; named apart from
  // has(object, name), the own-property helper above, which a second declaration would hoist over.
  function handles(id) { return typeof state.handlers[id] === "function"; }
  function inReadingPane(focus) {
    var cell = focus && typeof focus.closest === "function" ? focus.closest(".hub-pane") : null;
    return !!cell && !!cell.querySelector(".hub-pane-pdf");
  }

  function keysOf(id) {
    var found = state.actions.filter(function (action) {
      return action.id === id;
    })[0];
    return found && Array.isArray(found.keys) ? found.keys.slice() : [];
  }

  function list() {
    return state.actions.map(function (action) {
      return { id: action.id, group: action.group, label: action.label,
        pages: Array.isArray(action.pages) ? action.pages.slice() : [],
        keys: Array.isArray(action.keys) ? action.keys.slice() : [],
        fields: !!action.fields, panel: !!action.panel,
        contexts: Array.isArray(action.contexts) ? action.contexts.slice()
          : [], handled: has(state.handlers, action.id) };
    });
  }

  // The delegators: the mode and the run by id live in pemacs-keymodes.js,
  // which loads after this object is frozen.
  function mode(name) {
    var modes = window.hubKeyModes;
    if (!modes) { return null; }
    if (arguments.length) { modes.set(name); }
    return modes.active();
  }

  function run(id) {
    var modes = window.hubKeyModes;
    return modes ? modes.run(id, has(state.handlers, id)
      ? state.handlers[id] : null) : false;
  }

  // --- the dispatcher -------------------------------------------------------

  function isField(element) {
    if (!element) { return false; }
    if (element.tagName === "INPUT") {
      return FIELD_FREE.indexOf((element.type || "").toLowerCase()) === -1;
    }
    return element.tagName === "TEXTAREA" || element.tagName === "SELECT"
      || element.isContentEditable === true;
  }

  // A button, a link, a fold's title, or an input that is pressed like a
  // button: Space and Enter belong to it.
  function isPressable(element) {
    return !!element && (PRESSABLE.indexOf(element.tagName) !== -1
      || (element.tagName === "INPUT" && FIELD_FREE.indexOf(
        (element.type || "").toLowerCase()) !== -1));
  }

  function stop(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  function takes(action, written, event, focus) {
    var inPanel = !!(focus && focus.closest && focus.closest(".hub-panel"));
    if (action.panel && !inPanel) { return false; }
    if (isField(focus) && !(action.panel && action.fields)
        && !(action.fields && withCtrlOrAlt(written))) {
      return false;
    }
    if ((written === "Space" || written === "Enter") && isPressable(focus)) {
      return false;
    }
    if (!withCtrlOrAlt(written) && document.querySelector("dialog[open]")) {
      return false;
    }
    if (event.repeat && !action.repeat) { return false; }
    return has(state.handlers, action.id);
  }

  function dispatch(event) {
    var viewer = PAGE === "viewer";
    // The viewer acts on keyCode 79 and 83 with Ctrl or Cmd alone
    // (viewer.mjs 26164 to 26170), whatever the layout or a composition.
    var bare = viewer && !event.altKey && !event.shiftKey
      && !!event.ctrlKey !== !!event.metaKey;
    if (bare && event.keyCode === 79 && !LOCAL) {
      stop(event);
      return;
    }
    var written = bare && event.keyCode === 83 ? "Ctrl+S" : describe(event);
    if (written === null) { return; }
    if (viewer && written === "Ctrl+O" && !LOCAL) {
      stop(event);
      return;
    }
    if (viewer && written === "Ctrl+S" && !loaded()) {
      stop(event);
      if (!event.repeat) {
        window.hubViewer.save();
      }
      return;
    }
    var focus = document.activeElement;
    // The active mode's map first, then the page's; a reading pane's cell keeps its own paging keys, which
    // only it knows, so a mode's movers step aside while the focus is in one.
    var active = window.hubKeyModes ? window.hubKeyModes.active() : null;
    var first = active && !inReadingPane(focus) ? holders(active, written) : [];
    var tried = first.concat(holders(PAGE, written).filter(function (a) {
      return first.indexOf(a) === -1;     // an action of both, tried once
    }));
    for (var i = 0; i < tried.length; i += 1) {
      if (!takes(tried[i], written, event, focus)) {
        continue;
      }
      var result;
      try {
        result = state.handlers[tried[i].id](event);
      } catch (error) {
        result = false;
      }
      if (result !== false) {
        stop(event);
        return;
      }
    }
    if (viewer && written === "Ctrl+S") {
      stop(event);            // never the viewer's download
    }
  }

  window.addEventListener("keydown", dispatch, true);

  // --- what this script registers on the viewer page ----------------------

  function clicker(id) {
    return function () {
      var button = document.getElementById(id);
      if (!button || button.disabled || button.offsetParent === null) {
        return false;
      }
      // A pointer's click (detail 1): the viewer reads a script's click
      // (detail 0) as a key press and would put a text box on the page.
      button.dispatchEvent(new MouseEvent("click", {bubbles: true,
        cancelable: true, view: window, detail: 1}));
      return true;
    };
  }

  if (PAGE === "viewer") {
    Object.keys(TOOLS).forEach(function (id) {
      on(id, clicker(TOOLS[id]));
    });
    on("save", function () {
      window.hubViewer.save();
      return true;
    });
  }

  window.hubKeys = Object.freeze({
    describe: describe,
    on: on,
    has: handles,
    keysOf: keysOf,
    list: list,
    ready: ready,
    loaded: loaded,
    holders: holders,
    mode: mode,
    run: run
  });

  // --- loading ------------------------------------------------------------

  function domReady() {
    return new Promise(function (resolve) {
      if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", resolve); } else { resolve(); }
    });
  }
  Promise.all([window.pemacsStore.shortcuts(), domReady()]).then(function (both) {
    settle(both[0]);
  }, function () {
    domReady().then(function () { settle(window.pemacsDefaults ? window.pemacsDefaults.shortcuts : null); });
  });
}());
