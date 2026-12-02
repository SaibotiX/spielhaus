// rooms/hub2/www/pemacs/hub-keytry.js — Try a key and the key fields of the
// Shortcuts page: the page's own script, a deferred line at the end of its
// content after hub-keys.js (both from app/pemacs/shortcutpage.py).
//
// Try a key (#try-key, its result #try-key-result): a key pressed into the
// field shows what the hub reads and what the key does, "The hub reads
// Ctrl+Z. In the viewer: Undo.", then for each mode that holds the key
// " In Keyboard mode: Next line." (the words from the JSON's `modes`, the
// holders from hubKeys.holders), then the reason a save would refuse the
// key (the viewer page's checks in shortcuts.py's order; the sentences
// from the JSON's `sentences`). A modifier alone shows "Now press a key
// with it."; an on-screen keyboard, which types without a readable key,
// leaves the field empty. Each key field of every form.shortcuts (one a
// key group) records the key pressed into it (Backspace or Delete empties
// it); without this script the user types the key's name, which the
// server reads the same way. Starts on DOMContentLoaded when a form or
// #try-key is there; does nothing without window.hubKeys.
// textContent only, no markup from data. Plain ES2017, no optional chaining.

(function () {
  "use strict";

  var MODIFIERS = ["Control", "Shift", "Alt", "Meta", "AltGraph"];
  var READS = "The hub reads {key}. In the viewer: {viewer}.";
  var MODIFIER_ALONE = "Now press a key with it.";
  // The order of shortcuts.py's checks (its _rule).
  var ORDER = ["VIEWER", "BLOCKED", "BROWSER", "CLIPBOARD", "TAB", "ALTGR",
    "SHIFT_DIGIT"];

  var keys = window.hubKeys;
  var answer = null;

  function fill(template, values) {
    var text = String(template);
    Object.keys(values).forEach(function (name) {
      text = text.split("{" + name + "}").join(values[name]);
    });
    return text;
  }

  function isLetter(text) {
    return Array.from(text).length === 1
      && text.toLowerCase() !== text.toUpperCase();
  }

  // The sentence a save would give for `written` (the viewer page's
  // checks), without its "{label}: " beginning, or "" when the key would
  // pass. A key the viewer uses gives no VIEWER reason when a window's
  // action holds it (Esc).
  function refusal(written) {
    var sentences = answer.sentences || {};
    var base = written.split("+").pop();
    var digit = /^[0-9]$/.test(base);
    var reasons = {
      BLOCKED: written === answer.blocked,
      VIEWER: (answer.viewer_keys || []).indexOf(written) !== -1
        && !keys.holders("viewer", written).some(function (action) {
          return action.panel === true;
        }),
      BROWSER: (answer.reserved || []).indexOf(written) !== -1,
      CLIPBOARD: (answer.clipboard || []).indexOf(written) !== -1,
      TAB: base === "Tab",
      ALTGR: /^Ctrl\+Alt\+(?:Shift\+)?[^+]+$/.test(written)
        && (digit || isLetter(base)),
      SHIFT_DIGIT: /(?:^|\+)Shift\+[0-9]$/.test(written)
    };
    var name = ORDER.filter(function (each) {
      return reasons[each] && typeof sentences[each] === "string";
    })[0];
    if (!name) { return ""; }
    var text = sentences[name].replace(/^\{label\}: /, "");
    text = fill(text, { key: written });
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function labelOn(scope, written) {
    var found = keys.holders(scope, written);
    return found.length ? found[0].label : "nothing";
  }

  // " In Keyboard mode: Next line." for each mode holding the key.
  function inModes(written) {
    return (Array.isArray(answer.modes) ? answer.modes : []).map(
      function (pair) {
        var found = keys.holders(pair[0], written);
        return found.length ? " " + pair[1] + ": " + found[0].label + "."
          : "";
      }).join("");
  }

  function tryKey(field, result) {
    field.addEventListener("keydown", function (event) {
      var written = keys.describe(event);
      if (written === "Tab" || written === "Shift+Tab") { return; }
      if (written === null) {
        if (MODIFIERS.indexOf(event.key) !== -1) {
          event.preventDefault();
          result.textContent = MODIFIER_ALONE;
        }
        return;
      }
      event.preventDefault();
      field.value = "";
      if (!keys.loaded() || !answer) { return; }
      var line = fill(READS, { key: written,
        viewer: labelOn("viewer", written) }) + inModes(written);
      var reason = refusal(written);
      result.textContent = reason ? line + " " + reason : line;
    });
    // An on-screen keyboard types without a readable key: keep the field empty.
    field.addEventListener("input", function () {
      field.value = "";
    });
  }

  function keyField(field) {
    field.addEventListener("keydown", function (event) {
      var written = keys.describe(event);
      if (written === null || written === "Tab" || written === "Shift+Tab") {
        if (written === null && MODIFIERS.indexOf(event.key) !== -1) {
          event.preventDefault();
        }
        return;
      }
      event.preventDefault();
      field.value = written === "Backspace" || written === "Delete" ? ""
        : written;
    });
  }

  function shortcutsPage() {
    var field = document.getElementById("try-key");
    var result = document.getElementById("try-key-result");
    var forms = document.querySelectorAll("form.shortcuts");
    if (!keys || (!forms.length && !field)) { return; }
    keys.ready(function (got) {
      answer = got;
    });
    if (field && result) {
      tryKey(field, result);
    }
    // One form a key group (shortcutpage.py): every form's key fields.
    Array.prototype.forEach.call(forms, function (form) {
      Array.prototype.forEach.call(form.querySelectorAll("input.key-field"),
        keyField);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", shortcutsPage);
  } else {
    shortcutsPage();
  }
}());
