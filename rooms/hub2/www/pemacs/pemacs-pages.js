// rooms/hub2/www/pemacs/pemacs-pages.js — the File menu of the viewer and the helpers its parts share.
// send() runs a promise (the store's); the folds keep one order whoever builds them first.
// The toolbar button "File" (#hubPagesButton, left of Save, not in the page view) opens the frame's anchored window
//   "pages" (title "File", width 380, never stored) with the mount div#hubPages: the folds in the order of ORDER
//   (hubBoxesForm "Boxes (Image occlusion)" built by the boxes, hubSplitForm "Split screen …", hubBlankForm
//   "Insert blank pages after page …", then other folds), last the fold "Shortcuts" (#hubShortcuts, the cheat
//   sheet, filled anew at each opening from hubKeys.list() by the answer's groups). Page fields get the current page.
// window.hubPages (frozen): make(tag, attributes, text), row(form, id, label, field), pageField(form, id, label, low),
//   pages(ids, low, notesLater) -> numbers | null, printed(page), send(work, prefix, done) (work() -> Promise of the
//   answer; a refusal keeps "Try Again"), refuse(text), handler(work), submit(form, text, id), section(title, id,
//   work) -> form, ready(fn), onOpen(fn), selectionText(), loadLabels(), selection(), toggle(), isOpen(), element(id).
// Keys: pages.menu presses File, cheatsheet opens the menu at the fold (hubKeys.on).
// Reads: hubPanes.active(), hubViewer, hubFrame, hubKeys. textContent and createElement only; ES2017.

(function () {
  "use strict";

  var hub = window.hubViewer;
  var SELECTION_MAX = 500;
  var PRINTED_MAX = 20;
  var ORDER = ["hubBoxesForm", "hubSplitForm", "hubBlankForm"];
  var SHEET_FAILED = "The shortcuts did not load.";
  var state = { opened: false, panel: null, button: null, selection: null, grabbed: null, waiting: [], openers: [],
    sheet: null };
  var labels = new WeakMap();   // pdfDocument -> {list, loading}

  function pane() { return window.hubPanes.active(); }
  function refuse(text) { hub.say(text, "refused"); }
  function isOpen() { return !!window.hubFrame && window.hubFrame.isOpen("pages"); }
  function element(id) { return state.panel ? state.panel.querySelector("#" + id) : null; }

  function make(tag, attributes, text) {
    var made = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { made.setAttribute(name, attributes[name]); });
    made.textContent = text || "";
    return made;
  }

  function number(id) {
    var field = element(id) || document.getElementById(id), text = field ? field.value.trim() : "";
    return /^[0-9]{1,6}$/.test(text) ? Number(text) : NaN;
  }

  function printed(page) {
    var file = pane().pdfDocument, known = file ? labels.get(file) : null, list = known ? known.list : null;
    return list && list[page - 1] ? String(list[page - 1]).split(/\s+/).join(" ").trim().slice(0, PRINTED_MAX) : "";
  }

  function row(form, id, label, field) {
    var line = make("p", { "class": "hub-pages-row" });
    line.appendChild(make("label", { "for": id }, label));
    line.appendChild(field);
    form.appendChild(line);
    return line;
  }

  // A page number with the printed label of its page beside it.
  function pageField(form, id, label, low) {
    var input = make("input", { id: id, type: "number", min: String(low), inputmode: "numeric", required: "required" });
    var note = make("span", { id: id + "Printed", "class": "hub-printed" });
    input.addEventListener("input", function () {
      var text = printed(Number(input.value));
      note.textContent = text ? "printed " + text : "";
    });
    row(form, id, label, input).appendChild(note);
    return input;
  }

  // The page numbers of the fields `ids`, or null after saying why not.
  function pages(ids, low, notesLater) {
    var numbers = ids.map(number), count = pane().pagesCount;
    var refused = !notesLater && hub.unsaved() ? "Save your notes first."
      : numbers.some(function (n) { return !(n >= low && n <= count); }) ? "Pages run from 1 to " + count + "."
        : numbers.length === 2 && numbers[0] > numbers[1] ? "The last page comes before the first." : null;
    if (refused) { refuse(refused); }
    return refused ? null : numbers;
  }

  function handler(work) {
    return function (event) {
      event.preventDefault();
      var button = event.target.querySelector("button[type=submit]");
      if (button) { button.disabled = true; }
      Promise.resolve().then(work).catch(function () {
        refuse("The viewer could not do this; open the file again.");
      }).then(function () { if (button) { button.disabled = false; } });
    };
  }

  // work() -> a Promise of the answer; a refusal ({sentence}) keeps the work with "Try Again".
  function send(work, prefix, done) {
    return Promise.resolve().then(work).then(function (answer) {
      hub.setPending(false);
      return done(answer);
    }, function (error) {
      var again = make("button", { type: "button", id: "hubRetry", "class": "hub-action" }, "Try Again");
      var why = error && typeof error.sentence === "string" && error.sentence ? error.sentence
        : hub.reason(error && typeof error.status === "number" ? error.status : 0, null);
      hub.setPending(true);
      again.addEventListener("click", function () {
        again.disabled = true;
        hub.say("Sending again…");
        send(work, prefix, done);
      });
      hub.say(prefix + why, "refused", [again]);
    });
  }

  // A fold of the menu with its form, placed by ORDER before the cheat sheet; null without a menu.
  function section(title, id, work) {
    if (!state.panel) { return null; }
    var details = make("details", { "class": "hub-pages-part" }), at = ORDER.indexOf(id), before = state.sheet;
    details.appendChild(make("summary", {}, title));
    var form = make("form", { id: id, novalidate: "novalidate" });
    form.addEventListener("submit", handler(work));
    details.appendChild(form);
    Array.prototype.some.call(state.panel.children, function (child) {
      var other = child.querySelector(":scope > form"), rank = other ? ORDER.indexOf(other.id) : -1;
      if (at !== -1 && rank !== -1 && rank > at) { before = child; return true; }
      return false;
    });
    state.panel.insertBefore(details, before && before.parentNode === state.panel ? before : null);
    return form;
  }

  function submit(form, text, id) {
    var button = make("button", { type: "submit", "class": "hub-action" }, text);
    if (id) { button.id = id; }
    form.appendChild(button);
    return button;
  }

  function ready(fn) { if (state.panel) { fn(); } else { state.waiting.push(fn); } }
  function onOpen(fn) { state.openers.push(fn); }

  function selectionText() {
    var text = String(window.getSelection() || "").split(/\s+/).join(" ").trim().slice(0, SELECTION_MAX);
    return text || null;
  }

  function buildPanel() {
    state.panel = make("div", { id: "hubPages", "class": "hub-pages" });
    state.sheet = make("details", { id: "hubShortcuts", "class": "hub-pages-part" });
    state.sheet.appendChild(make("summary", {}, "Shortcuts"));
    state.panel.appendChild(state.sheet);
    state.waiting.splice(0).forEach(function (fn) { fn(); });
  }

  // Opens the menu with the current page in every page field (not those marked data-hub-own), or closes it.
  async function toggle() {
    var current = pane();
    if (isOpen()) { return window.hubFrame.close("pages"); }
    state.selection = state.grabbed !== null ? state.grabbed : selectionText();
    state.grabbed = null;
    var first = !state.opened;
    state.opened = true;
    if (current.pdfDocument) {
      await loadLabels();
      current = pane();
      state.panel.querySelectorAll("input[type=number]").forEach(function (input) {
        if (input.hasAttribute("data-hub-own")) { return; }
        input.max = String(current.pagesCount);
        input.value = String(current.page);
        input.dispatchEvent(new Event("input"));
      });
    }
    window.hubFrame.open("pages", { kind: "anchored", anchor: state.button, side: "below", width: 380,
      closeOutside: true, stored: false, title: "File", mount: state.panel,
      onClose: function () { state.button.setAttribute("aria-expanded", "false"); } });
    state.button.setAttribute("aria-expanded", "true");
    state.openers.forEach(function (fn) { fn(first); });
    refreshSheet();
  }

  function loadLabels() {
    var file = pane().pdfDocument;
    if (!file) { return Promise.resolve(null); }
    if (!labels.has(file)) {
      var entry = { list: null, loading: null };
      entry.loading = file.getPageLabels().catch(function () { return null; })
        .then(function (found) { entry.list = found; return found; });
      labels.set(file, entry);
    }
    return labels.get(file).loading;
  }

  // --- the cheat sheet ------------------------------------------------------------------------------------------

  // A mode's action says which mode after its label when the viewer page is not among its pages.
  function contextWords(action, answer) {
    var modes = {};
    (answer && Array.isArray(answer.modes) ? answer.modes : []).forEach(function (pair) { modes[pair[0]] = pair[1]; });
    if (!action.contexts.length || action.pages.indexOf("viewer") !== -1) { return ""; }
    return " · " + action.contexts.map(function (c) { return modes[c] || c; }).join(" · ");
  }

  function fillSheet(answer) {
    var sheet = state.sheet, keys = window.hubKeys, good = !!answer && !!keys && keys.loaded();
    while (sheet.childNodes.length > 1) { sheet.removeChild(sheet.lastChild); }
    state.panel.appendChild(sheet);
    if (!good) { sheet.appendChild(make("p", { "class": "hub-line hub-line-refused" }, SHEET_FAILED)); return; }
    var shown = keys.list().filter(function (action) { return action.handled && action.keys.length > 0; });
    (Array.isArray(answer.groups) ? answer.groups : []).forEach(function (group) {
      var members = shown.filter(function (action) { return action.group === group[0]; });
      if (members.length === 0) { return; }
      sheet.appendChild(make("p", { "class": "hub-keys-heading" }, group[1]));
      var list = make("dl", { "class": "hub-keys" });
      members.forEach(function (action) {
        var term = list.appendChild(make("dt"));
        action.keys.forEach(function (key, n) {
          term.appendChild(document.createTextNode(n > 0 ? " or " : ""));
          term.appendChild(make("kbd", {}, key));
        });
        list.appendChild(make("dd", {}, action.label + contextWords(action, answer)));
      });
      sheet.appendChild(list);
    });
  }

  function refreshSheet() {
    if (!state.sheet) { return; }
    if (window.hubKeys) { window.hubKeys.ready(fillSheet); } else { fillSheet(null); }
  }

  function showSheet() {
    if (!state.panel || !state.sheet) { return false; }
    var opening = !isOpen();
    Promise.resolve(opening ? toggle() : null).then(function () {
      if (!isOpen()) { return; }
      if (!opening) { refreshSheet(); }
      state.sheet.open = true;
      state.sheet.scrollIntoView({ block: "nearest" });
      state.sheet.firstChild.focus();
    });
    return true;
  }

  function pressPages() {
    if (!state.button) { return false; }
    state.button.click();
    return true;
  }

  function addButton() {
    var save = document.getElementById("hubSave");
    if (!hub || !save) { return; }
    buildPanel();
    state.button = make("button", { type: "button", id: "hubPagesButton", "class": "hub-pages-button",
      "aria-controls": "hubPages", "aria-expanded": "false", title: "File" }, "File");
    state.button.addEventListener("pointerdown", function () { state.grabbed = !isOpen() ? selectionText() : null; });
    state.button.addEventListener("click", toggle);
    save.parentNode.insertBefore(state.button, save);
  }

  window.hubPages = Object.freeze({
    make: make,
    row: row,
    pageField: pageField,
    pages: pages,
    printed: printed,
    send: send,
    refuse: refuse,
    handler: handler,
    submit: submit,
    section: section,
    ready: ready,
    onOpen: onOpen,
    selectionText: selectionText,
    loadLabels: loadLabels,
    selection: function () { return state.selection; },
    toggle: toggle,
    isOpen: isOpen,
    element: element
  });

  if (window.hubKeys) {
    window.hubKeys.on("pages.menu", pressPages);
    window.hubKeys.on("cheatsheet", showSheet);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", addButton);
  } else {
    addButton();
  }
}());
