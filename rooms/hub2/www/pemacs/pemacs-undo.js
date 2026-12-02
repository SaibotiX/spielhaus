// rooms/hub2/www/pemacs/pemacs-undo.js — Undo and Redo on the viewer page, per scope.
// The buttons need only Save (the local backend has no document id); the scopes' words
//   are the page's and the boxes'.
// window.hubUndo (frozen): register(scope, {undo, redo, canUndo, canRedo, root, label}), unregister(scope),
//   activate(scope), active(), undo(), redo(), update().
// The active scope is the one touched last (pointerdown or focusin on window, capture); "viewer" is the viewer's
//   own notes through its event bus (`editingaction`), every undo or redo marking the file changed
//   (hubViewer.markChanged). Buttons #hubUndo and #hubRedo before Save; keys `undo` and `redo` through hubKeys.on.
// Reads: hubViewer (bus, say, range, markChanged), hubKeys (keysOf, on, ready). textContent only; ES2017.

(function () {
  "use strict";

  var scopes = new Map();
  var current = "viewer";
  var undoButton = null;
  var redoButton = null;
  var keys = { undo: "", redo: "" };
  var viewer = { canUndo: false, canRedo: false, opened: 0 };
  // What the buttons say per scope; another scope says its name.
  var WORDS = { viewer: "on the page", boxes: "boxes" };
  var FRESH = "Undo starts fresh after this change.";

  function ask(fn) {
    if (typeof fn !== "function") {
      return false;
    }
    try {
      return fn() === true;
    } catch (error) {
      return false;
    }
  }

  // --- the scopes -------------------------------------------------------

  function register(scope, parts) {
    if (typeof scope !== "string" || !scope || !parts
        || typeof parts.undo !== "function") {
      return false;
    }
    var redo = typeof parts.redo === "function" ? parts.redo : null;
    // Deleted first, so the new one is the last registered.
    scopes.delete(scope);
    scopes.set(scope, {
      undo: parts.undo,
      redo: redo,
      canUndo: typeof parts.canUndo === "function" ? parts.canUndo
        : function () { return true; },
      canRedo: typeof parts.canRedo === "function" ? parts.canRedo
        : function () { return redo !== null; },
      root: parts.root || null,
      label: typeof parts.label === "string" && parts.label ? parts.label
        : ""
    });
    update();
    return true;
  }

  function activate(scope) {
    if (!scopes.has(scope)) {
      return false;
    }
    if (scope !== current) {
      current = scope;
      update();
    }
    return true;
  }

  function active() { return current; }

  function unregister(scope) {
    if (scope === "viewer" || !scopes.delete(scope)) { return false; }
    current = current === scope ? "viewer" : current;
    update();
    return true;
  }

  function act(which) {
    var scope = scopes.get(current);
    if (!scope) {
      return false;
    }
    var fn = which === "undo" ? scope.undo : scope.redo;
    var can = which === "undo" ? scope.canUndo : scope.canRedo;
    if (typeof fn !== "function" || !ask(can)) {
      return false;
    }
    try {
      fn();
    } finally {
      update();
    }
    return true;
  }

  function undo() { return act("undo"); }
  function redo() { return act("redo"); }

  // The scope whose root holds the target, the last registered first.
  function rootScope(target) {
    var found = null;
    scopes.forEach(function (scope, name) {
      var root = scope.root;
      if (!root) {
        return;
      }
      var hit = false;
      if (typeof root === "function") {
        try {
          hit = root(target) === true;
        } catch (error) {
          hit = false;
        }
      } else if (typeof root.contains === "function") {
        hit = root.contains(target);
      }
      if (hit) {
        found = name;
      }
    });
    return found;
  }

  function touched(event) {
    var target = event.target;
    if (!target || target.nodeType !== 1) {
      return;
    }
    // The two buttons act on the scope that is active; they change none.
    if (target.closest("#hubUndo, #hubRedo")) {
      return;
    }
    var name = rootScope(target), back = event.type === "focusin" && target.id === "viewerContainer";
    // The frame gives the focus back to the container itself when a window closes: no touch, so the boxes drawn in it stay
    if (name === null && target.closest("#viewerContainer") && !(back && current === "boxes")) {
      name = "viewer";
    }
    if (name !== null) {
      activate(name);
    }
  }

  window.addEventListener("pointerdown", touched, true);
  window.addEventListener("focusin", touched, true);

  // --- the viewer's own notes ---------------------------------------------

  function viewerBus() {
    var hub = window.hubViewer;
    return hub && typeof hub.bus === "function" ? hub.bus() : null;
  }

  function markChanged() {
    if (window.hubViewer && typeof window.hubViewer.markChanged === "function") {
      window.hubViewer.markChanged();
    }
  }

  // One undo or redo through the viewer's bus; the viewer then leaves its
  // own flag unset, so the hub marks the file as changed itself.
  function send(name) {
    var bus = viewerBus();
    if (!bus) {
      return;
    }
    bus.dispatch("editingaction", { source: window, name: name });
    markChanged();
  }

  // The viewer's `_hasChanges`: what a Save resets.
  function hasChanges() {
    return this._annotationStorageModified === true
      || (this.pdfThumbnailViewer
        && typeof this.pdfThumbnailViewer.hasStructuralChanges === "function"
        && this.pdfThumbnailViewer.hasStructuralChanges())
      || this._mergedDocumentNeedsSaving === true;
  }

  // The file reopened: said when the line is hidden or plain (never
  // refused, with actions or the page view's line).
  function freshHistory() {
    var hub = window.hubViewer, line = document.getElementById("hubStatus");
    if (!hub || typeof hub.say !== "function" || (hub.range && hub.range() !== null)) {
      return;
    }
    if (line && !line.hidden && (line.classList.contains("refused")
        || line.classList.contains("hub-range-line")
        || line.querySelector("a, button:not(.hub-status-close)"))) {
      return;
    }
    hub.say(FRESH);
  }

  register("viewer", {
    undo: function () { send("undo"); },
    redo: function () { send("redo"); },
    canUndo: function () { return viewer.canUndo; },
    canRedo: function () { return viewer.canRedo; }
  });

  document.addEventListener("webviewerloaded", function () {
    var app = window.PDFViewerApplication;
    if (!app || !app.initializedPromise) {
      return;
    }
    app.initializedPromise.then(function () {
      app._hasChanges = hasChanges;
      var bus = viewerBus();
      if (!bus) {
        return;
      }
      bus.on("documentloaded", function () {   // a Save's reset also takes the title's "* " away
        var storage = app.pdfDocument ? app.pdfDocument.annotationStorage : null, reset = storage ? storage.onResetModified : null;
        if (storage) { storage.onResetModified = function () { if (typeof reset === "function") { reset(); } app.setTitle(); }; }
        viewer.opened += 1;
        if (viewer.opened > 1) {
          freshHistory();
        }
      });
      // An undo the viewer's own keys made (Undo moved off Ctrl+Z) also
      // counts as a change: a redo appears, or the undo state turns.
      bus.on("editingstateschanged", function (event) {
        var details = event && event.details ? event.details : {};
        var was = { undo: viewer.canUndo, redo: viewer.canRedo };
        if ("hasSomethingToUndo" in details) {
          viewer.canUndo = details.hasSomethingToUndo === true;
        }
        if ("hasSomethingToRedo" in details) {
          viewer.canRedo = details.hasSomethingToRedo === true;
        }
        if (viewer.canUndo !== was.undo || (viewer.canRedo && !was.redo)) {
          markChanged();
        }
        update();
      });
    });
  });

  // --- the buttons ------------------------------------------------------

  function titled(words, key) { return key ? words + " (" + key + ")" : words; }

  function scopeWords(scope) {
    return Object.prototype.hasOwnProperty.call(WORDS, scope) ? WORDS[scope] : scope;
  }

  function nameButton(button, text) { button.title = text; button.setAttribute("aria-label", text); }

  function update() {
    if (!undoButton || !redoButton) {
      return;
    }
    var scope = scopes.get(current);
    undoButton.disabled = !(scope && ask(scope.canUndo));
    redoButton.disabled = !(scope && scope.redo !== null
      && ask(scope.canRedo));
    var words = " (" + scopeWords(current) + ")";
    nameButton(undoButton, scope && scope.label ? scope.label
      : titled("Undo" + words, keys.undo));
    nameButton(redoButton, titled("Redo" + words, keys.redo));
  }

  function keepFocus(event) { event.preventDefault(); }

  function makeButton(id, text, words, action) {
    var button = document.createElement("button");
    button.type = "button";
    button.id = id;
    button.className = "hub-undo";
    button.textContent = text;
    button.setAttribute("aria-label", words);
    button.title = words;
    button.disabled = true;
    // Tapping never moves the focus out of a text field (mousedown too,
    // for browsers that move the focus on mousedown).
    button.addEventListener("pointerdown", keepFocus);
    button.addEventListener("mousedown", keepFocus);
    button.addEventListener("click", function () {
      action();
    });
    return button;
  }

  function readKeys() {
    var hubKeys = window.hubKeys;
    if (!hubKeys || typeof hubKeys.keysOf !== "function") {
      return;
    }
    var undoKeys = hubKeys.keysOf("undo") || [];
    var redoKeys = hubKeys.keysOf("redo") || [];
    keys.undo = undoKeys.length ? undoKeys[0] : "";
    keys.redo = redoKeys.length ? redoKeys[0] : "";
  }

  function addButtons() {
    var hub = window.hubViewer;
    var save = document.getElementById("hubSave");
    if (!hub || hub.range() !== null || !save
        || document.getElementById("hubUndo")) {
      return;
    }
    undoButton = makeButton("hubUndo", "↶", "Undo", undo);
    redoButton = makeButton("hubRedo", "↷", "Redo", redo);
    save.parentNode.insertBefore(undoButton, save);
    save.parentNode.insertBefore(redoButton, save);
    readKeys();
    update();
  }

  // --- the keys ---------------------------------------------------------

  // A key with nothing to undo is still taken, so the browser does
  // nothing either.
  if (window.hubKeys) {
    window.hubKeys.on("undo", function () {
      window.hubUndo.undo();
      return true;
    });
    window.hubKeys.on("redo", function () {
      window.hubUndo.redo();
      return true;
    });
    window.hubKeys.ready(function () {
      readKeys();
      update();
    });
  }

  window.hubUndo = Object.freeze({
    register: register,
    activate: activate,
    unregister: unregister,
    active: active,
    undo: undo,
    redo: redo,
    update: update
  });

  // pemacs-viewer.js adds Save at DOMContentLoaded first (script order).
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", addButtons);
  } else {
    addButtons();
  }
}());
