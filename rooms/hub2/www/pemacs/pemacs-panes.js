// rooms/hub2/www/pemacs/pemacs-panes.js — the split screen's grid and the one place a script asks which pane is active.
// The layout and the other file's address go through
//   pemacsStore (layout.split, viewerUrl); in the local backend every reading pane shows the open file (id 0).
// split(shape) makes div#hubPanes.hub-split before #viewerContainer, which moves into cell 0; cells are
//   div.hub-pane[data-hub-pane=n]; an empty cell shows "Open…" (hubPaneOpen.chooser); the lines are hubPaneLines'.
// window.hubPanes (frozen): active(), onPageRendered(fn), onActive(fn), panes(), isSplit(), state() -> {shape, sizes},
//   split(shape[, sizes]), resetSizes(), close(), closeCell(index), openPdf(index, {documentId, page, zoom, size}),
//   swap(index), next(), pageRendered.
// Keys: panes.next through hubKeys.on; F6 by its own capture keydown on window while split.
// Reads: hubViewer, hubPanePdf, hubPaneLayout, hubPaneLines, hubPaneOpen, pemacsStore. ES2017.

(function () {
  "use strict";

  var SHAPES = ["cols", "rows", "four"];
  var MIN_PERCENT = 10, MAX_PERCENT = 90;
  var UNSAVED = "Save the file first: your drawings on the pages are not saved yet.";

  var callbacks = [], activeListeners = [];
  var st = { cells: [], shape: null, sizes: [50], activeIndex: 0, grid: null };

  function hub() { return window.hubViewer || null; }
  function bus() { var h = hub(); return h ? h.bus() : null; }
  function say(text, kind) { var h = hub(); if (h) { h.say(text, kind); } }
  function byId(id) { return document.getElementById(id); }
  function clear(element) { while (element.firstChild) { element.removeChild(element.firstChild); } }
  function isField(element) {
    return !!element && (["INPUT", "TEXTAREA", "SELECT"].indexOf(element.tagName) !== -1
      || element.isContentEditable === true);
  }
  function store() { return window.pemacsStore; }
  function local() { return store().backend() === "local"; }
  // The open file's id for a pane: the hub's document, 0 for the local file.
  function mainId() { var h = hub(); return local() ? 0 : h ? h.id() : null; }

  // --- the panes ------------------------------------------------------------

  function appPane() {
    var h = hub(), app = h && typeof h.app === "function" ? h.app() : null;
    var file = app && app.pdfDocument ? app.pdfDocument : null;
    return { kind: "app", index: 0, app: app, pdfDocument: file, documentId: mainId(),
      version: h ? h.base() : null, page: file ? app.page : null,
      pagesCount: file ? app.pagesCount : null, container: byId("viewerContainer") };
  }
  function isDocument(cell) {     // a reading pane counts once it holds a document (a stalled one does not)
    return !!cell && (cell.index === 0 || (cell.kind === "pdf" && !!cell.pane && !!cell.pane.pdfDocument));
  }
  function active() {
    var cell = st.cells[st.activeIndex];
    return cell && cell.index > 0 && isDocument(cell) ? cell.pane : appPane();
  }
  function paneOf(cell) {
    if (cell.index === 0) { return appPane(); }
    if (cell.kind === "pdf" && cell.pane) { return cell.pane; }
    if (cell.kind === "pdf") { return Object.assign({ kind: "loading", container: cell.element, index: cell.index }, cell.opening); }
    return { kind: "empty", container: cell.element, index: cell.index };
  }
  function panes() {
    if (!st.grid) { return [appPane()]; }
    return st.cells.map(paneOf);
  }
  function isSplit() { return st.grid !== null; }
  function layoutSave(byHand) {
    if (window.hubPaneLayout) { window.hubPaneLayout.save(byHand === true); }
  }
  function resize() { var b = bus(); if (b) { b.dispatch("resize", { source: window }); } }

  // The application's page is kept across a move of #viewerContainer.
  function keepingPage(work) {
    var h = hub(), app = h ? h.app() : null, page = app && app.pdfDocument ? app.page : null;
    work();
    resize();
    if (page !== null) { app.page = page; }
  }

  // --- the cells ------------------------------------------------------------

  function openButton(index) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "hub-pane-open";
    button.textContent = "Open…";
    button.addEventListener("click", function () {
      var opener = window.hubPaneOpen, cell = st.cells[index];
      if (opener && typeof opener.chooser === "function" && cell && button.parentNode === cell.element) {
        cell.element.replaceChild(opener.chooser(index), button);
      }
    });
    return button;
  }

  // The cell's pane destroyed; it shows "Open…".
  function emptyCell(cell) {
    cell.seq += 1;
    if (cell.kind === "pdf" && cell.pane) { try { cell.pane.destroy(); } catch (error) { /* half built */ } }
    cell.kind = "empty";
    cell.pane = cell.opening = null;
    clear(cell.element);
    cell.element.appendChild(openButton(cell.index));
    if (st.activeIndex === cell.index) { activate(0); }
  }

  function makeCell(index) {
    var element = document.createElement("div");
    element.className = "hub-pane";
    element.setAttribute("data-hub-pane", String(index));
    var cell = { index: index, element: element, kind: index === 0 ? "app" : "empty", pane: null, seq: 0 };
    if (index > 0) { element.appendChild(openButton(index)); }
    return cell;
  }
  function dropCell(cell) {
    emptyCell(cell);
    cell.element.remove();
  }

  // --- the sizes and the lines ------------------------------------------------

  function cleanSizes(shape, sizes) {
    var count = shape === "four" ? 2 : 1, given = Array.isArray(sizes) ? sizes.map(Number) : [];
    var ok = given.length === count && given.every(function (n) {
      return Number.isInteger(n) && n >= MIN_PERCENT && n <= MAX_PERCENT;
    });
    return ok ? given : (count === 2 ? [50, 50] : [50]);
  }
  function applySizes() {
    if (!st.grid) { return; }
    var cols = st.shape === "rows" ? null : st.sizes[0];
    var rows = st.shape === "cols" ? null : st.sizes[st.shape === "four" ? 1 : 0];
    if (cols !== null) { st.grid.style.setProperty("--hub-cols", cols + "%"); } else { st.grid.style.removeProperty("--hub-cols"); }
    if (rows !== null) { st.grid.style.setProperty("--hub-rows", rows + "%"); } else { st.grid.style.removeProperty("--hub-rows"); }
  }
  function setSize(slot, percent) {
    if (!(slot >= 0 && slot < st.sizes.length) || !Number.isFinite(percent)) { return; }
    st.sizes[slot] = Math.min(MAX_PERCENT, Math.max(MIN_PERCENT, Math.round(percent * 100) / 100));
    applySizes();
  }
  // The lines' hooks (pemacs-panelines.js): the clamp, the save after a drag or the last key, the sizes.
  var LINE_HOOKS = { setSize: setSize, finish: function () { resize(); layoutSave(false); },
    sizes: function () { return st.sizes.slice(); } };
  function lines() { return window.hubPaneLines || null; }
  function buildLines() {
    if (lines()) { window.hubPaneLines.build(st.grid, st.shape, st.sizes, LINE_HOOKS); }
  }
  function resetSizes() {
    if (!st.grid) { return; }
    st.sizes = st.sizes.map(function () { return 50; });
    applySizes();
    if (lines()) { lines().update(st.sizes); }
    resize();
    layoutSave(false);
  }

  // --- building, reshaping, closing ------------------------------------------

  function split(shape, sizes) {
    var main = byId("mainContainer"), viewer = byId("viewerContainer");
    if (SHAPES.indexOf(shape) === -1 || !main || !viewer) { return false; }
    var count = shape === "four" ? 4 : 2, given = cleanSizes(shape, sizes);
    keepingPage(function () {
      if (!st.grid) {
        var grid = document.createElement("div"), first = makeCell(0), mark = document.createElement("span");
        grid.id = "hubPanes";
        grid.className = "hub-split";
        grid.addEventListener("pointerdown", touched, true);
        grid.addEventListener("focusin", touched);
        mark.className = "hub-pane-main";
        mark.textContent = "Main pane";
        main.insertBefore(grid, viewer);
        first.element.appendChild(viewer);
        first.element.appendChild(mark);
        grid.appendChild(first.element);
        st.grid = grid;
        st.cells = [first];
        activate(0);
      }
      while (st.cells.length > count) { dropCell(st.cells.pop()); }
      while (st.cells.length < count) {
        var cell = makeCell(st.cells.length);
        st.cells.push(cell);
        st.grid.appendChild(cell.element);
      }
      st.shape = shape;
      st.sizes = given;
      SHAPES.forEach(function (name) { st.grid.classList.toggle("hub-split-" + name, name === shape); });
      applySizes();
      buildLines();
    });
    layoutSave(true);
    return true;
  }

  function close() {
    if (!st.grid) { return; }
    var main = byId("mainContainer"), viewer = byId("viewerContainer"), grid = st.grid, h = hub();
    var had = st.activeIndex;
    st.activeIndex = 0;
    keepingPage(function () {
      st.cells.slice(1).forEach(dropCell);
      if (lines()) { lines().destroy(); }
      main.insertBefore(viewer, grid);
      grid.remove();
    });
    st.grid = st.shape = null;
    st.cells = [];
    st.sizes = [50];
    if (had !== 0) { notifyActive(); }
    layoutSave(true);
    if (h && (h.id() !== null || h.key())) {       // the kept split deleted (and forgotten); a failure leaves it
      if (window.hubPaneLayout && window.hubPaneLayout.forget) { window.hubPaneLayout.forget(); }
      store().layout.split.save(null).catch(function () { return null; });
    }
  }

  function closeCell(index) {
    var cell = st.cells[index], active = document.activeElement, box = document.getElementById("viewerContainer");
    var inside = !active || active === document.body || !!(cell && cell.element && cell.element.contains(active)); if (!cell || index === 0) { return; }
    emptyCell(cell); if (inside && box) { box.focus({ preventScroll: true }); }   // the focus to the document, as pemacs-frame.js's finish does
    if (!st.cells.slice(1).some(function (other) { return other.kind !== "empty"; })) { close(); return; }
    layoutSave(true);
  }

  // --- opening a pane -----------------------------------------------------------

  function openPdf(index, options) {
    var cell = st.cells[index], pdf = window.hubPanePdf, o = options || {};
    if (!cell || index === 0) { return Promise.reject(new Error("no such cell")); }
    if (!pdf || typeof pdf.open !== "function") { return Promise.reject(new Error("no reading pane")); }
    emptyCell(cell);
    clear(cell.element);
    cell.kind = "pdf";        // until the pane answers: {kind: "loading", documentId, page, zoom, size}
    cell.opening = { documentId: String(o.documentId), page: Number(o.page) || 1, zoom: o.zoom, size: Number(o.size) || 0 };
    var seq = cell.seq;
    return pdf.open(cell.element, { documentId: o.documentId, page: o.page, zoom: o.zoom,
      onPage: function () { layoutSave(false); }, onZoom: function () { layoutSave(false); },
      onActivate: function () { activate(index); }
    }).then(function (pane) {
      if (cell.seq !== seq) { pane.destroy(); throw new Error("replaced"); }
      pane.index = index;
      cell.pane = pane;
      cell.opening = null;
      layoutSave(false);
      return pane;
    }, function (error) {
      if (cell.seq === seq) { emptyCell(cell); }
      throw error;
    });
  }

  // --- the active pane -----------------------------------------------------------

  function notifyActive() {
    var pane = active();
    activeListeners.slice().forEach(function (listener) {
      try { listener(pane); } catch (error) { /* one listener never stops the others */ }
    });
  }
  function activate(index) {
    var cell = st.cells[index];
    if (!st.grid || !isDocument(cell)) { return; }
    var changed = st.activeIndex !== index;
    st.activeIndex = index;
    st.cells.forEach(function (other) {
      other.element.classList.toggle("hub-pane-active", other === cell);
      if (other === cell) { other.element.setAttribute("aria-current", "true"); } else { other.element.removeAttribute("aria-current"); }
    });
    if (changed) { notifyActive(); }
  }
  function touched(event) {
    var element = event.target instanceof window.Element ? event.target.closest(".hub-pane") : null;
    if (!element || !st.grid) { return; }
    var index = Number(element.getAttribute("data-hub-pane"));
    if (isDocument(st.cells[index])) { activate(index); }
  }
  function next() {
    if (!st.grid) { return false; }
    var indexes = st.cells.filter(isDocument).map(function (cell) { return cell.index; });
    if (indexes.length < 2) { return false; }
    activate(indexes[(indexes.indexOf(st.activeIndex) + 1) % indexes.length]);
    var container = active().container;
    if (container && typeof container.focus === "function") {
      try { container.focus({ preventScroll: true }); } catch (error) { /* no focus */ }
    }
    return true;
  }
  function onActive(callback) { if (typeof callback === "function") { activeListeners.push(callback); } }

  // --- "Make main" -----------------------------------------------------------

  function swap(index) {
    var cell = st.cells[index], h = hub();
    if (!cell || cell.kind !== "pdf" || !cell.pane || !h) { return; }
    var app = h.app(), pane = cell.pane, mainPage = app && app.pdfDocument ? app.page : 1;
    if (h.unsaved()) { say(UNSAVED, "refused"); return; }
    if (local() || String(pane.documentId) === String(h.id())) {       // the same file twice: the pages change places
      if (app && app.pdfDocument) { app.page = pane.page || 1; }
      pane.goTo(mainPage);
      layoutSave(false);
      return;
    }
    var module = window.hubPaneLayout, layout = module ? module.layoutObject() : null;
    var other = Number(pane.documentId);
    function go() {      // Back returns to the old main file
      var target = store().viewerUrl(other, { page: pane.page || 1, back: true });
      if (target) { window.location.assign(target); }
    }
    if (!layout || !Array.isArray(layout.panes)) { go(); return; }
    layout.panes[index] = { kind: "pdf", document: Number(h.id()), page: mainPage, zoom: "width" };
    store().layout.split.save(layout, other).then(go, go);
  }

  // --- the renders --------------------------------------------------------------------

  function pageRendered(pane, pageNumber, pageDiv, viewport) {
    callbacks.slice().forEach(function (callback) {
      try { callback(pane, pageNumber, pageDiv, viewport); } catch (error) { /* one tool never stops the others */ }
    });
  }
  function rendered(event) {
    var source = event && event.source ? event.source : null;
    pageRendered(appPane(), event ? event.pageNumber : null, source ? source.div : null, source ? source.viewport : null);
  }
  function onPageRendered(callback) { if (typeof callback === "function") { callbacks.push(callback); } }

  // --- the viewer's events and the keys ----------------------------------------------

  document.addEventListener("webviewerloaded", function () {
    var app = window.PDFViewerApplication;
    if (!app || !app.initializedPromise) { return; }
    app.initializedPromise.then(function () {
      var b = bus();
      if (!b) { return; }
      b.on("pagerendered", rendered);
      b.on("annotationeditormodechanged", function (event) {       // a note tool: the main pane
        var lib = window.pdfjsLib, types = lib ? lib.AnnotationEditorType : null;
        var none = types ? types.NONE : 0, disabled = types ? types.DISABLE : -1;
        if (event && typeof event.mode === "number" && event.mode !== none && event.mode !== disabled) { activate(0); }
      });
    });
  });

  if (window.hubKeys) { window.hubKeys.on("panes.next", function () { return next(); }); }
  // F6 is not in the registry: taken here, outside a field, while split.
  window.addEventListener("keydown", function (event) {
    if (event.key !== "F6" || !st.grid || isField(document.activeElement)) { return; }
    if (next()) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);

  window.hubPanes = Object.freeze({
    active: active, onPageRendered: onPageRendered, onActive: onActive, panes: panes, isSplit: isSplit,
    split: split, close: close, closeCell: closeCell, openPdf: openPdf,
    swap: swap, next: next, resetSizes: resetSizes,
    state: function () { return { shape: st.shape, sizes: st.sizes.map(Math.round) }; },
    pageRendered: pageRendered
  });
}());
