// rooms/hub2/www/pemacs/pemacs-panelayout.js — the split screen's layout, kept per file and brought back with it.
// The layout is read and saved through pemacsStore.layout.split (hub: the document's layout route;
//   local: localStorage per file key).
// window.hubPaneLayout (frozen): layoutObject() -> {v: 1, split, sizes, panes: [{kind: "app"} | {kind: "pdf",
//   document, page, zoom} | {kind: "empty"}]} or null; save(byHand) (1 s after the last
//   call, one save in flight, nothing when the text equals the last kept); forget(); restore() (after the first
//   `documentloaded`: opens the grid and its reading panes; below 700 px as two rows, never saved back meanwhile).
// Reads: hubViewer, hubPanes, pemacsStore. The one element it makes is p.hub-pane-gone. ES2017.

(function () {
  "use strict";

  var SAVE_MS = 1000;
  var NARROW = 700;          // px: below it two panes one above the other
  var SHAPES = ["cols", "rows", "four"];
  var NOT_SAVED = "The split screen was not saved; it stays until you close the file.";
  var WIDER = "The four-way split needs a wider screen.";
  var GONE = "That file is gone.";

  var st = { timer: null, busy: false, queued: null, told: false, restoring: false,
    reduced: false, restored: false, lastSaved: null };

  function hub() { return window.hubViewer || null; }
  function grid() { return window.hubPanes || null; }
  function say(text, kind) { var h = hub(); if (h) { h.say(text, kind); } }

  // The same text as Python's json.dumps(sort_keys=True, separators=(",", ":")).
  function canonical(value) {
    if (Array.isArray(value)) { return "[" + value.map(canonical).join(",") + "]"; }
    if (value && typeof value === "object") {
      return "{" + Object.keys(value).sort().map(function (key) {
        return JSON.stringify(key) + ":" + canonical(value[key]);
      }).join(",") + "}";
    }
    return JSON.stringify(value);
  }

  function entryOf(pane) {
    if (pane.kind === "app") { return { kind: "app" }; }
    if (pane.kind === "pdf" || pane.kind === "loading") {     // a pane still loading keeps its file
      var zoom = pane.zoom === "width" || pane.zoom === "page" ? pane.zoom : Number(pane.zoom);
      return { kind: "pdf", document: Number(pane.documentId), page: Number(pane.page) || 1,
        zoom: typeof zoom === "number" && zoom > 0 ? Math.round(zoom) : "width" };
    }
    return { kind: "empty" };
  }

  function layoutObject() {
    var panes = grid();
    if (!panes || !panes.isSplit()) { return null; }
    var shape = panes.state();
    if (SHAPES.indexOf(shape.shape) === -1) { return null; }
    return { v: 1, split: shape.shape, sizes: shape.sizes.slice(),
      panes: panes.panes().map(entryOf) };
  }

  // --- saving -----------------------------------------------------------------

  function onFile(h) { return !!h && (h.id() !== null || !!h.key()); }

  function send(text, id) {
    st.busy = true;
    window.pemacsStore.layout.split.save(JSON.parse(text), id).then(function () {
      st.lastSaved = text;
    }).catch(function () {
      if (!st.told) { st.told = true; say(NOT_SAVED, "refused"); }
    }).then(function () {
      var next = st.queued, panes = grid();
      st.busy = false;
      st.queued = null;
      if (!panes || !panes.isSplit()) { return; }      // closed meanwhile: its `layout=` stands
      if (next !== null && next !== st.lastSaved) { send(next, id); }
    });
  }

  function post() {
    var panes = grid(), h = hub();
    if (!panes || !panes.isSplit() || !onFile(h) || st.restoring || st.reduced) {
      return;
    }
    var object = layoutObject();
    if (!object) { return; }
    var text = canonical(object);
    if (text === st.lastSaved) { return; }
    if (st.busy) { st.queued = text; return; }
    send(text, h.id());
  }

  function forget() {
    clearTimeout(st.timer);
    st.lastSaved = null;
    st.queued = null;
  }

  function save(byHand) {
    if (byHand === true) { st.reduced = false; }
    if (st.restoring || st.reduced) { return; }
    clearTimeout(st.timer);
    st.timer = setTimeout(post, SAVE_MS);
  }

  // --- restoring ----------------------------------------------------------------

  function gone(panes, index) {
    var cell = panes.panes()[index];
    if (!cell || cell.kind !== "empty" || !cell.container) { return; }
    var line = document.createElement("p");
    line.className = "hub-pane-gone";
    line.textContent = GONE;
    cell.container.insertBefore(line, cell.container.firstChild);
  }

  function apply(layout, panes) {
    var narrow = window.innerWidth < NARROW;
    var shape = narrow && layout.split !== "rows" ? "rows" : layout.split;
    var sizes = Array.isArray(layout.sizes) ? layout.sizes : [];
    if (shape !== layout.split) {
      sizes = [layout.split === "four" ? sizes[1] : sizes[0]];
      if (layout.split === "four") { say(WIDER); }
    }
    st.restoring = true;
    if (!panes.split(shape, sizes)) { st.restoring = false; return Promise.resolve(false); }
    var opens = panes.panes().slice(1).map(function (cell) {
      var entry = layout.panes[cell.index] || {};
      if (entry.kind === "pdf") {
        return panes.openPdf(cell.index, { documentId: entry.document, page: entry.page,
          zoom: entry.zoom }).then(function () { return true; }, function (error) {
          if (error && error.message === "gone") { gone(panes, cell.index); }
          return false;
        });
      }
      return Promise.resolve(true);
    });
    return Promise.all(opens).then(function () {
      st.lastSaved = canonical(layout);
      st.reduced = shape !== layout.split;
      st.restoring = false;
      return true;
    });
  }

  function restore() {
    var h = hub(), panes = grid();
    if (st.restored || !panes || !onFile(h) || h.range() !== null) {
      return Promise.resolve(false);
    }
    st.restored = true;
    return window.pemacsStore.layout.split.get().then(function (layout) {
      if (!layout || SHAPES.indexOf(layout.split) === -1 || !Array.isArray(layout.panes)) {
        return false;
      }
      return apply(layout, panes);
    }).catch(function () {
      st.restoring = false;
      return false;
    });
  }

  document.addEventListener("webviewerloaded", function () {
    var app = window.PDFViewerApplication;
    if (!app || !app.initializedPromise) { return; }
    app.initializedPromise.then(function () {
      var h = hub(), bus = h ? h.bus() : null;
      if (bus) { bus.on("documentloaded", function () { restore(); }); }
    });
  });

  window.hubPaneLayout = Object.freeze({
    layoutObject: layoutObject,
    save: save,
    forget: forget,
    restore: restore
  });
}());
