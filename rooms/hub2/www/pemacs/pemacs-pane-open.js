// rooms/hub2/www/pemacs/pemacs-pane-open.js — the split screen's chooser: the File menu's fold "Split screen …",
// the same form in an empty cell and behind a pane's "Open…".
// What: This File Again or A File of the Hub (hub backend; pemacsStore.siblings, this
//   folder's PDFs then the others); no file from the computer, no notes, no cards, no hint lines.
// form.hub-split-form: How (Side by Side, One Above the Other, Four Panes; below 700 px One Above the Other only),
//   What, the file list with a filter, Open, Equal Sizes and Close the Split Screen while split. The large-file rule:
//   with two files above hubPanePdf.LARGE open, a third is refused.
// window.hubPaneOpen (frozen): fold(), chooser(index, {cancel, onCancel}). Key panes.split opens the fold.
// Reads: hubPanes, hubPages, hubPanePdf, hubViewer, hubKeys, hubSheet, pemacsStore. createElement and textContent;
//   ES2017.

(function () {
  "use strict";

  var hub = window.hubViewer;
  var LARGE_AT_ONCE = 2;
  var FOLD_WAIT_MS = 4000;
  var SHAPES = [["cols", "Side by Side"], ["rows", "One Above the Other"], ["four", "Four Panes"]];
  var KINDS = [["again", "This File Again"], ["hub", "A File of the Hub"]];
  var WORDS = { fold: "Split screen …", full: "Every pane is in use; close one first.", gone: "That file is gone.",
    large: "Two large files are open; close one first." };
  var FAILED = "The viewer could not do this; open the file again.";
  var records = new WeakMap();
  var state = { fold: null, wish: 0, registered: false };

  function panes() { return window.hubPanes || null; }
  function store() { return window.pemacsStore; }
  function local() { return store().backend() === "local"; }
  function mainId() { return local() ? 0 : hub.id(); }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function refuse(text) { if (window.hubPages) { window.hubPages.refuse(text); } else if (hub) { hub.say(text, "refused"); } }
  function phone() { return !!window.hubSheet && window.hubSheet.phone(); }
  function signIn() { var why = hub ? hub.reason(401, null) : ""; return why.charAt(0).toUpperCase() + why.slice(1); }

  // --- the form -------------------------------------------------------------------------------------------------

  function build(form, index, options) {
    var rec = { form: form, index: index, filled: false, radios: [] };
    records.set(form, rec);
    rec.shape = make("fieldset", { "class": "hub-split-shape" });
    rec.shape.appendChild(make("legend", {}, "How"));
    SHAPES.forEach(function (pair) {
      var label = make("label", {}), radio = make("input", { type: "radio", name: "shape", value: pair[0] });
      radio.checked = pair[0] === "cols";
      label.appendChild(radio);
      label.appendChild(document.createTextNode(" " + pair[1]));
      rec.shape.appendChild(label);
      rec.radios.push(radio);
    });
    form.appendChild(rec.shape);
    var whatLabel = make("label", {}, "What");
    rec.what = make("select", { "class": "hub-split-what" });
    KINDS.forEach(function (pair) {
      if (pair[0] === "hub" && local()) { return; }
      rec.what.appendChild(make("option", { value: pair[0] }, pair[1]));
    });
    whatLabel.appendChild(rec.what);
    form.appendChild(whatLabel);
    rec.hubRow = make("div", { "class": "hub-split-hubfile" });
    rec.filter = make("input", { type: "search", "class": "hub-split-filter", "aria-label": "Filter" });
    rec.file = make("select", { "class": "hub-split-file", "aria-label": "File" });
    rec.hubRow.appendChild(rec.filter);
    rec.hubRow.appendChild(rec.file);
    form.appendChild(rec.hubRow);
    rec.open = make("button", { type: "submit", "class": "hub-action" }, "Open");
    rec.equal = make("button", { type: "button", "class": "hub-action hub-split-equal" }, "Equal Sizes");
    rec.close = make("button", { type: "button", "class": "hub-action hub-split-close" }, "Close the Split Screen");
    [rec.open, rec.equal, rec.close].forEach(function (button) { form.appendChild(button); });
    if (options.cancel) {
      rec.cancel = make("button", { type: "button", "class": "hub-action" }, "Cancel");
      rec.cancel.addEventListener("click", function () {
        form.remove();
        if (typeof options.onCancel === "function") { options.onCancel(); }
      });
      form.appendChild(rec.cancel);
    }
    rec.what.addEventListener("change", function () { refresh(form); });
    rec.filter.addEventListener("input", function () { narrow(rec); });
    rec.file.addEventListener("change", function () { refresh(form); });
    rec.equal.addEventListener("click", function () { if (panes()) { panes().resetSizes(); } });
    rec.close.addEventListener("click", function () { if (panes()) { panes().close(); } refresh(form); });
    refresh(form);
    return rec;
  }

  function currentShape() {
    var grid = panes(), now = grid && typeof grid.state === "function" ? grid.state() : null;
    return now && typeof now.shape === "string" ? now.shape : null;
  }

  function refresh(form) {
    var rec = records.get(form);
    if (!rec) { return; }
    var grid = panes(), split = !!grid && grid.isSplit(), small = phone(), current = split ? currentShape() : null;
    rec.shape.hidden = split && rec.index !== null;
    rec.radios.forEach(function (radio) { radio.parentNode.hidden = small && radio.value !== "rows"; });
    if (small) {
      rec.radios[1].checked = true;
    } else if (current && rec.shape.getAttribute("data-shown") !== current) {
      rec.radios.forEach(function (radio) { radio.checked = radio.value === current; });
    }
    rec.shape.setAttribute("data-shown", current || "");
    rec.equal.hidden = !split;
    rec.close.hidden = !split;
    rec.hubRow.hidden = rec.what.value !== "hub";
    if (rec.what.value === "hub" && !rec.filled) { fill(rec); }
    rec.open.disabled = rec.what.value === "hub" && !chosenFile(rec);
  }

  function chosenShape(rec) {
    if (phone()) { return "rows"; }
    var checked = rec.radios.filter(function (radio) { return radio.checked; })[0];
    return checked ? checked.value : "cols";
  }

  function chosenFile(rec) {
    var option = rec.file.selectedIndex >= 0 ? rec.file.options[rec.file.selectedIndex] : null;
    return option && !option.disabled && !option.hidden && option.value ? option : null;
  }

  // --- the files of the hub (filled once per form) --------------------------------------------------------------

  function option(doc, text) {
    var element = make("option", { value: String(doc.id) }, text);
    element.setAttribute("data-size", String(doc.size));
    return element;
  }

  function fill(rec) {
    rec.filled = true;
    if (local() || hub.id() === null) { return null; }
    var id = String(hub.id()), none = function () { return []; };
    return Promise.all([store().siblings(false).catch(none), store().siblings(true).catch(none)]).then(function (lists) {
      var listed = {};
      lists[0].filter(isPdf).forEach(function (doc) {
        listed[String(doc.id)] = true;
        rec.file.appendChild(option(doc, doc.title));
      });
      var rest = lists[1].filter(function (doc) { return isPdf(doc) && !listed[String(doc.id)] && String(doc.id) !== id; });
      if (rest.length > 0) {
        var group = make("optgroup", { label: "All Files" });
        rest.forEach(function (doc) { group.appendChild(option(doc, doc.title + (doc.folder ? " · " + doc.folder : ""))); });
        rec.file.appendChild(group);
      }
      narrow(rec);
    });
  }

  function isPdf(doc) { return !!doc && doc.ext === "pdf"; }

  function narrow(rec) {
    var words = rec.filter.value.toLowerCase().split(/\s+/).filter(Boolean), first = null;
    Array.prototype.forEach.call(rec.file.options, function (element) {
      var text = element.textContent.toLowerCase();
      var shown = words.every(function (word) { return text.indexOf(word) !== -1; });
      element.hidden = !shown;
      element.disabled = !shown;
      if (shown && first === null) { first = element; }
    });
    Array.prototype.forEach.call(rec.file.querySelectorAll("optgroup"), function (group) {
      group.hidden = !Array.prototype.some.call(group.children, function (child) { return !child.hidden; });
    });
    if (!chosenFile(rec)) { rec.file.selectedIndex = first ? first.index : -1; }
    refresh(rec.form);
  }

  // --- Open -----------------------------------------------------------------------------------------------------

  function mainSize() {
    var app = hub.app(), file = app ? app.pdfDocument : null;
    if (!file || typeof file.getDownloadInfo !== "function") { return Promise.resolve(0); }
    return file.getDownloadInfo().then(function (info) { return info && info.length > 0 ? info.length : 0; },
      function () { return 0; });
  }

  function tooLarge(size, cell) {
    var limit = window.hubPanePdf ? Number(window.hubPanePdf.LARGE) : NaN;
    if (!(limit > 0) || !(size > limit)) { return Promise.resolve(false); }
    return mainSize().then(function (main) {
      var open = panes().panes().filter(function (pane) {
        return (pane.kind === "pdf" || pane.kind === "loading") && pane.index !== cell && Number(pane.size) > limit;
      }).length + (main > limit ? 1 : 0);
      if (open >= LARGE_AT_ONCE) { refuse(WORDS.large); return true; }
      return false;
    });
  }

  function openFile(cell, documentId, page, size) {
    return panes().openPdf(cell, { documentId: documentId, page: page, zoom: "width", size: size || 0 }).catch(function (error) {
      var why = error && error.message;
      if (why === "gone") { refuse(WORDS.gone); return null; }
      if (why === "signin") { refuse(signIn()); return null; }
      if (why === "replaced") { return null; }
      throw error;
    });
  }

  function firstEmpty() {
    var empty = panes().panes().filter(function (pane) { return pane.kind === "empty" && pane.index > 0; })[0];
    return empty ? empty.index : null;
  }

  function cellFor(rec) {
    var grid = panes();
    if (!grid.isSplit()) {
      grid.split(chosenShape(rec));
      return grid.isSplit() ? 1 : null;
    }
    if (rec.index !== null) { return rec.index; }
    var shape = chosenShape(rec);
    if (!rec.shape.hidden && shape !== currentShape()) { grid.split(shape); }
    var cell = firstEmpty();
    if (cell === null) { refuse(WORDS.full); }
    return cell;
  }

  async function run(form) {
    var rec = records.get(form);
    if (!rec || !panes() || !hub || !hub.hasFile()) { return; }
    var kind = rec.what.value, picked = kind === "hub" ? chosenFile(rec) : null;
    if (kind === "hub" && !picked) { return; }
    try {
      var cell = cellFor(rec);
      if (cell === null) { return; }
      if (kind === "again") {
        var app = hub.app(), size = await mainSize();
        if (await tooLarge(size, cell)) { return; }
        await openFile(cell, mainId(), app && app.pdfDocument ? app.page : 1, size);
      } else {
        var bytes = Number(picked.getAttribute("data-size")) || 0;
        if (await tooLarge(bytes, cell)) { return; }
        await openFile(cell, Number(picked.value), 1, bytes);
      }
    } finally {
      refresh(form);
    }
  }

  function chooser(index, options) {
    var form = make("form", { "class": "hub-split-form", novalidate: "novalidate" });
    build(form, typeof index === "number" ? index : null, options || {});
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var button = records.get(form).open;
      button.disabled = true;
      run(form).catch(function () { refuse(FAILED); }).then(function () {
        button.disabled = false;
        refresh(form);
      });
    });
    return form;
  }

  // --- the fold and the key -------------------------------------------------------------------------------------

  function makeFold() {
    var tools = window.hubPages;
    if (state.fold || !tools) { return; }
    var form = tools.section(WORDS.fold, "hubSplitForm", function () { return run(form); });
    if (!form) { return; }
    form.classList.add("hub-split-form");
    build(form, null, {});
    form.parentNode.addEventListener("toggle", function () { refresh(form); });
    state.fold = form;
    tools.onOpen(function () {
      refresh(form);
      if (state.wish && Date.now() - state.wish < FOLD_WAIT_MS) { focusFold(); }
      state.wish = 0;
    });
  }

  function focusFold() {
    var form = state.fold;
    if (!form) { return; }
    var rec = records.get(form);
    form.parentNode.open = true;
    refresh(form);
    var first = rec.radios.filter(function (radio) { return !rec.shape.hidden && !radio.parentNode.hidden; })[0];
    (first || rec.what).focus();
    form.parentNode.scrollIntoView({ block: "nearest" });
  }

  function splitKey() {
    var button = document.getElementById("hubPagesButton");
    if (!button || !state.fold) { return false; }
    if (!window.hubPages.isOpen()) {
      state.wish = Date.now();
      button.click();
    } else {
      focusFold();
    }
    return true;
  }

  function fold() {
    if (!hub || hub.range() !== null || !window.hubPages) { return; }
    window.hubPages.ready(makeFold);
    if (!state.registered) {
      state.registered = true;
      if (window.hubKeys) { window.hubKeys.on("panes.split", splitKey); }
    }
  }

  window.hubPaneOpen = Object.freeze({ fold: fold, chooser: chooser });

  fold();
}());
