// rooms/hub2/www/pemacs/pemacs-pane-pdf.js — the reading pane of the split screen: a small viewer on pdf.js.
// The file's bytes come from pemacsStore.file(id) (hub) or from the open file's
//   pdfDocument.getData() (local, document 0); no fetch of its own.
// window.hubPanePdf (frozen): open(container, {documentId, page, zoom, onPage, onZoom, onActivate}) -> Promise<pane>,
//   LARGE (bytes of a large file). The bar is hubFrame.head with "p." [page] "of N", −, +, Make Main, Open…, ×.
// pane: {kind: "pdf", pdfDocument, documentId, version, page, pagesCount, container, index, size, zoom, goTo(n),
//   zoomTo("width" | "page" | percent), destroy()}. Pages in view (and one each side) render with the saved notes
//   and a TextLayer; every render calls hubPanes.pageRendered. A minute without a byte stops the read.
// Keys: a capture keydown on window per pane (n, j, p, k, the page and arrow keys, Space, Home, End, Ctrl with + - 0)
//   while the pane is hubPanes.active(). A pane of the open hub file reloads after a Save (hubViewer.base()).
// No markup from data; style-property writes only; ES2017.

(function () {
  "use strict";

  var SHOW_LOADING = 5242880;     // bytes: above it the pane shows its loading line
  var LARGE = 20971520;           // bytes: a large file (the chooser's rule)
  var STALL_SECONDS = 60;         // without a byte the read stops
  var WATCH_MS = 1000;            // a same-file pane reads hubViewer.base()
  var SETTLE_MS = 150;            // after the last scroll or resize
  var MARGIN = 20;                // px kept beside a page that fits the width
  var STEPS = [50, 75, 100, 125, 150, 200, 300, 400];
  var FIELDS = ["INPUT", "TEXTAREA", "SELECT"], PRESSABLE = ["BUTTON", "A", "SUMMARY"];
  var URL_OPTIONS = ["cMapUrl", "cMapPacked", "standardFontDataUrl", "wasmUrl", "iccUrl"];
  var STALLED = "The file stopped loading. Close a pane, then open it again.";
  var FAILED = "The viewer could not do this; open the file again.";      // pemacs-pages.js's

  function lib() { return window.pdfjsLib || null; }
  function option(name) {
    var options = window.PDFViewerApplicationOptions;
    return options && typeof options.get === "function" ? options.get(name) : undefined;
  }
  function megabytes(bytes) { return String(Math.floor(bytes / 1048576)); }
  function clear(element) { while (element.firstChild) { element.removeChild(element.firstChild); } }
  function isField(element) {
    return !!element && (FIELDS.indexOf(element.tagName) !== -1 || element.isContentEditable === true);
  }
  function isPressable(element) { return !!element && PRESSABLE.indexOf(element.tagName) !== -1; }
  function button(className, text, label, title) {
    var element = document.createElement("button");
    element.type = "button"; element.className = className;
    element.textContent = text;
    if (label) { element.setAttribute("aria-label", label); }
    if (title) { element.title = title; }
    return element;
  }
  function setScale(pane, scale) {
    pane.scale = scale;
    pane.parts.viewer.style.setProperty("--scale-factor", String(scale));
  }

  // --- the bar and the viewer div ----------------------------------------------

  function build(container, pane) {
    var label = document.createElement("label"), field = document.createElement("input"), count = document.createElement("span");
    var loading = Object.assign(document.createElement("p"), { className: "hub-pane-loading hub-line" }), viewer = document.createElement("div"), bar;
    label.textContent = "p.";
    field.className = "hub-pane-page";
    field.type = "number"; field.min = "1";
    field.setAttribute("inputmode", "numeric"); field.setAttribute("aria-label", "Page");
    label.appendChild(field);
    count.className = "hub-pane-count"; count.textContent = "of 0";
    var out = button("hub-pane-zoom-out", "−", "Zoom out"), into = button("hub-pane-zoom-in", "+", "Zoom in");
    var swap = button("hub-pane-swap", "Make Main", null, "Make this pane the main one");
    var choose = button("hub-pane-choose", "Open…");
    bar = window.hubFrame.head({ title: "", tools: [label, count, out, into, swap, choose], closeLabel: "Close this pane",
      onClose: function () { if (window.hubPanes) { window.hubPanes.closeCell(pane.object.index); } } });
    bar.querySelector(".hub-panel-close").classList.add("hub-pane-close");
    loading.hidden = true; loading.setAttribute("aria-live", "polite");
    viewer.className = "hub-pane-pdf pdfViewer"; viewer.tabIndex = 0;
    [bar, loading, viewer].forEach(function (part) { container.appendChild(part); });
    field.addEventListener("change", function () {
      var number = Number(field.value);
      if (number >= 1) { goTo(pane, number); } else { field.value = String(pane.object.page); }
    });
    out.addEventListener("click", function () { stepZoom(pane, -1); });
    into.addEventListener("click", function () { stepZoom(pane, 1); });
    swap.addEventListener("click", function () { if (window.hubPanes) { window.hubPanes.swap(pane.object.index); } });
    choose.addEventListener("click", function () {
      var opener = window.hubPaneOpen;
      if (opener && typeof opener.chooser === "function" && !container.querySelector(".hub-split-form")) {
        container.insertBefore(opener.chooser(pane.object.index, { cancel: true }), viewer);
      }
    });
    viewer.addEventListener("scroll", function () {
      clearTimeout(pane.scrollTimer);
      pane.scrollTimer = setTimeout(function () { renderVisible(pane); }, SETTLE_MS);
    });
    function activate() { if (typeof pane.options.onActivate === "function") { pane.options.onActivate(); } }
    viewer.addEventListener("pointerdown", activate, true);
    viewer.addEventListener("focusin", activate);
    return { bar: bar, field: field, count: count, loading: loading, viewer: viewer };
  }

  // --- fetching the file ----------------------------------------------------------

  // The local file: a copy of the open document's bytes (pdf.js transfers the data it is given).
  function localBytes(pane) {
    var h = window.hubViewer, app = h ? h.app() : null;
    if (!app || !app.pdfDocument) { return Promise.reject(new Error("gone")); }
    return app.pdfDocument.getData().then(function (data) {
      pane.object.size = data.length;
      return data.slice(0);
    });
  }

  function fetchFile(pane) {
    var controller = typeof window.AbortController === "function" ? new window.AbortController() : null;
    var stall = null, stalled = false, store = window.pemacsStore;
    if (store.backend() === "local") { return localBytes(pane); }
    pane.aborter = controller;
    arm();                                // the wait for the headers counts too
    function arm() {
      clearTimeout(stall);
      stall = setTimeout(function () {
        stalled = true;
        if (controller) { controller.abort(); }
      }, STALL_SECONDS * 1000);
    }
    return store.file(pane.documentId, { signal: controller ? controller.signal : undefined,
      onHeaders: function (version, total) {
        pane.object.version = version;
        if (total) { pane.object.size = total; }   // the large-file rule counts a load in progress
        arm();
      },
      onProgress: function (loaded, total) {
        arm();
        if (Math.max(loaded, total) > SHOW_LOADING) {
          pane.parts.loading.hidden = false;
          pane.parts.loading.textContent = "Loading " + megabytes(loaded) + " of " + megabytes(total || loaded) + " MB…";
        }
      }
    }).then(function (got) {
      clearTimeout(stall);
      pane.object.size = got.size;
      return got.data;
    }, function (error) {
      clearTimeout(stall);
      throw stalled ? new Error("stalled") : error;
    });
  }

  function openDocument(data) {
    var params = { data: data, isEvalSupported: false, enableXfa: false };
    URL_OPTIONS.forEach(function (name) {
      var value = option(name);
      if (typeof value === "string" || typeof value === "boolean") { params[name] = value; }
    });
    var task = lib().getDocument(params);
    return task.promise.then(function (doc) { return { task: task, doc: doc }; });
  }

  // --- the pages ---------------------------------------------------------------------

  function scaleFor(pane) {
    var base = pane.first, viewer = pane.parts.viewer;
    var width = viewer.clientWidth - MARGIN, height = viewer.clientHeight - MARGIN;
    if (pane.object.zoom === "width") { return Math.max(0.1, width / base.width); }
    if (pane.object.zoom === "page") { return Math.max(0.1, Math.min(width / base.width, height / base.height)); }
    return pane.object.zoom / 100 * lib().PixelsPerInch.PDF_TO_CSS_UNITS;
  }

  function layoutPages(pane) {
    var viewer = pane.parts.viewer, set = lib().setLayerDimensions;
    clear(viewer);
    pane.records = [];
    setScale(pane, scaleFor(pane));
    for (var n = 1; n <= pane.object.pagesCount; n += 1) {
      var div = document.createElement("div"), wrapper = document.createElement("div");
      div.className = "page"; div.setAttribute("data-page-number", String(n));
      wrapper.className = "canvasWrapper";
      div.appendChild(wrapper);
      set(div, pane.first);          // a page not yet seen takes page 1's size
      set(wrapper, pane.first);
      viewer.appendChild(div);
      pane.records.push({ number: n, div: div, wrapper: wrapper, canvas: null, textDiv: null,
        textLayer: null, task: null, token: null, page: null, rendered: false, scale: null });
    }
    pane.parts.count.textContent = "of " + pane.object.pagesCount;
    pane.parts.field.max = String(pane.object.pagesCount);
  }

  // Every canvas of the wrapper and every text layer of the page go, whichever chain made them.
  function release(record) {
    record.token = null;                  // a chain still running is no longer current
    if (record.task) { record.task.cancel(); record.task = null; }
    if (record.textLayer) { record.textLayer.cancel(); record.textLayer = null; }
    Array.prototype.slice.call(record.wrapper.querySelectorAll("canvas")).forEach(function (canvas) {
      canvas.width = canvas.height = 0; canvas.remove();
    });
    record.canvas = null;
    Array.prototype.slice.call(record.div.children).forEach(function (child) {
      if (child.classList.contains("textLayer")) { clear(child); child.remove(); }
    });
    record.textDiv = null;
    if (record.page && record.rendered) { record.page.cleanup(); }
    record.rendered = false;
    record.scale = null;
  }

  function getPage(pane, record) {
    if (record.page) { return Promise.resolve(record.page); }
    return pane.doc.getPage(record.number).then(function (page) { record.page = page; return page; });
  }

  function textLayer(record, page, viewport) {
    var div = document.createElement("div"), Layer = lib().TextLayer;
    div.className = "textLayer";
    record.div.appendChild(div);
    record.textDiv = div;
    record.textLayer = new Layer({ textContentSource: page.streamTextContent(), container: div, viewport: viewport });
    return record.textLayer.render().catch(function () { /* cancelled or no text */ });
  }

  // One chain per page at a time: its token is on the record from the start (before getPage answers), and
  // a chain acts, and clears record.task, only while its token is the record's.
  function ensure(pane, record) {
    if (record.scale === pane.scale && (record.rendered || record.token)) { return; }
    release(record);
    record.scale = pane.scale;
    var seq = pane.seq, library = lib(), token = {};
    record.token = token;
    function current() { return record.token === token && pane.seq === seq && !pane.destroyed; }
    getPage(pane, record).then(function (page) {
      if (!current() || record.scale !== pane.scale) { return null; }
      var viewport = page.getViewport({ scale: pane.scale }), outputScale = new library.OutputScale();
      var maxPixels = Number(option("maxCanvasPixels")), canvas = document.createElement("canvas");
      library.setLayerDimensions(record.div, viewport);
      library.setLayerDimensions(record.wrapper, viewport);
      outputScale.limitCanvas(viewport.width, viewport.height, maxPixels >= 0 ? maxPixels : 16777216, -1);
      canvas.width = Math.floor(viewport.width * outputScale.sx);
      canvas.height = Math.floor(viewport.height * outputScale.sy);
      record.wrapper.appendChild(canvas);
      record.canvas = canvas;
      record.task = page.render({ canvasContext: canvas.getContext("2d", { alpha: false }), viewport: viewport,
        annotationMode: library.AnnotationMode.ENABLE,
        transform: outputScale.scaled ? [outputScale.sx, 0, 0, outputScale.sy, 0, 0] : null });
      return record.task.promise.then(function () {
        if (!current()) { return false; }
        record.task = null;
        record.rendered = true;
        return textLayer(record, page, viewport).then(function () { return true; });
      }).then(function (drawn) {
        var panes = window.hubPanes;
        if (drawn && current() && panes && typeof panes.pageRendered === "function") {
          panes.pageRendered(pane.object, record.number, record.div, viewport);
        }
      });
    }).catch(function () {                 // cancelled by a zoom, a reload or a close
      if (record.token === token) { record.task = null; record.token = null; }
    });
  }

  // The pages whose rect meets the pane's, widened by one page's height.
  function renderVisible(pane) {
    if (!pane.doc || pane.destroyed) { return; }
    var viewer = pane.parts.viewer, top = viewer.scrollTop, bottom = top + viewer.clientHeight;
    var pad = pane.records.length ? pane.records[0].div.offsetHeight : 0;
    pane.records.forEach(function (record) {
      var start = record.div.offsetTop, end = start + record.div.offsetHeight;
      if (end >= top - pad && start <= bottom + pad) { ensure(pane, record); } else { release(record); }
    });
    updatePage(pane);
  }

  // `page` = the page whose centre is nearest the pane's centre.
  function updatePage(pane) {
    var viewer = pane.parts.viewer, middle = viewer.scrollTop + viewer.clientHeight / 2;
    var best = null, distance = Infinity;
    pane.records.forEach(function (record) {
      var gap = Math.abs(record.div.offsetTop + record.div.offsetHeight / 2 - middle);
      if (gap < distance) { distance = gap; best = record.number; }
    });
    if (best !== null) { setPage(pane, best); }
  }
  function setPage(pane, number) {
    var changed = pane.object.page !== number;
    pane.object.page = number;
    pane.parts.field.value = String(number);
    if (changed && typeof pane.options.onPage === "function") { pane.options.onPage(number); }
  }
  function goTo(pane, number) {
    var count = pane.object.pagesCount;
    if (!count) { return; }
    number = Math.min(count, Math.max(1, Math.round(Number(number)) || 1));
    pane.parts.viewer.scrollTop = pane.records[number - 1].div.offsetTop;
    setPage(pane, number);
    renderVisible(pane);
  }

  // A new scale: the style variable resizes every page, the pages in view render again.
  function rescale(pane, scale) {
    var page = pane.object.page;
    setScale(pane, scale);
    pane.records.forEach(release);
    goTo(pane, page);
  }
  function zoomTo(pane, value) {
    var percent = Number(value), fit = value === "width" || value === "page";
    if (!pane.doc || !(fit || (percent >= 25 && percent <= 400))) { return; }
    pane.object.zoom = fit ? value : Math.round(percent);
    rescale(pane, scaleFor(pane));
    if (typeof pane.options.onZoom === "function") { pane.options.onZoom(pane.object.zoom); }
  }
  function stepZoom(pane, direction) {
    if (!pane.doc) { return; }
    var current = Math.round(pane.scale / lib().PixelsPerInch.PDF_TO_CSS_UNITS * 100);
    var up = STEPS.filter(function (step) { return step > current; });
    var down = STEPS.filter(function (step) { return step < current; });
    zoomTo(pane, direction > 0 ? (up.length ? up[0] : STEPS[STEPS.length - 1])
      : (down.length ? down[down.length - 1] : STEPS[0]));
  }

  // A fit zoom follows the pane's own size (a dragged line, a window resize).
  function watchSize(pane) {
    if (typeof window.ResizeObserver !== "function") { return; }
    pane.sizer = new window.ResizeObserver(function () {
      clearTimeout(pane.sizeTimer);
      pane.sizeTimer = setTimeout(function () {
        if (!pane.doc || pane.destroyed) { return; }
        var scale = scaleFor(pane);
        if (Math.abs(scale - pane.scale) >= 0.001) { rescale(pane, scale); }
      }, SETTLE_MS);
    });
    pane.sizer.observe(pane.parts.viewer);
  }

  // --- the keys -------------------------------------------------------------------

  // As pemacs-keys.js's takes(): the focus on the page, this pane's pages or elsewhere in its cell but never on a
  // field or a pressable element (Space is theirs, the arrows the split line's), and no dialog open (Ctrl apart).
  function ownsKeys(pane, event) {
    var focus = document.activeElement, cell = pane.parts.viewer.parentNode;
    if (!(event.ctrlKey || event.metaKey) && document.querySelector("dialog[open]")) { return false; }
    if (!focus || focus === document.body || focus === document.documentElement || focus === pane.parts.viewer) { return true; }
    return !!cell && cell.contains(focus) && !isField(focus) && !isPressable(focus);
  }

  function onKey(pane, event) {
    var panes = window.hubPanes;
    if (!panes || panes.active() !== pane.object || !pane.doc || event.altKey || !ownsKeys(pane, event)) { return; }
    var key = event.key, viewer = pane.parts.viewer, page = pane.object.page, handled = true;
    if (event.ctrlKey || event.metaKey) {
      if (key === "+" || key === "=") { stepZoom(pane, 1); } else if (key === "-") { stepZoom(pane, -1); } else if (key === "0") {
        zoomTo(pane, "width");
      } else { handled = false; }
    } else if (event.shiftKey) {
      if (key === " ") { viewer.scrollTop -= viewer.clientHeight - MARGIN; } else { handled = false; }
    } else if (key === "n" || key === "j" || key === "PageDown" || key === "ArrowDown") { goTo(pane, page + 1); } else if (
      key === "p" || key === "k" || key === "PageUp" || key === "ArrowUp") { goTo(pane, page - 1); } else if (key === " ") {
      viewer.scrollTop += viewer.clientHeight - MARGIN;
    } else if (key === "Home") { goTo(pane, 1); } else if (key === "End") { goTo(pane, pane.object.pagesCount); } else {
      handled = false;
    }
    if (handled) { event.preventDefault(); event.stopImmediatePropagation(); }
  }

  // --- loading, reloading, destroying ---------------------------------------------------

  function dropDocument(pane) {
    pane.records.forEach(release);
    pane.records = [];
    if (pane.task) { pane.task.destroy(); pane.task = null; }
    pane.doc = null;
    pane.object.pdfDocument = null;
  }

  function load(pane, page) {
    var seq = pane.seq;
    function current() { return pane.seq === seq && !pane.destroyed; }
    return fetchFile(pane).then(function (data) {
      if (!current()) { throw new Error("replaced"); }
      return openDocument(data);
    }).then(function (opened) {
      if (!current()) { opened.task.destroy(); throw new Error("replaced"); }
      pane.task = opened.task;
      pane.doc = opened.doc;
      pane.object.pdfDocument = opened.doc;
      pane.object.pagesCount = opened.doc.numPages;
      pane.parts.loading.hidden = true;
      return opened.doc.getPage(1);
    }).then(function (first) {
      if (!current()) { throw new Error("replaced"); }
      pane.first = first.getViewport({ scale: 1 });
      layoutPages(pane);
      pane.records[0].page = first;
      goTo(pane, page);
      return pane.object;
    });
  }

  function showLine(pane, text, refused) {       // the pane's one line, a refusal marked
    pane.parts.loading.hidden = false; pane.parts.loading.textContent = text; pane.parts.loading.classList.toggle("hub-line-refused", !!refused);
  }
  // A reload that failed says why in the pane: stalled, signed out (pemacs-viewer.js's reason) or another failure.
  function showFailed(pane, error) {
    var why = error && error.message, h = window.hubViewer, reason = h ? h.reason(401, null) : FAILED;
    if (why === "replaced") { return; }
    showLine(pane, why === "stalled" ? STALLED : why === "signin" ? reason.charAt(0).toUpperCase() + reason.slice(1) : FAILED, true);
  }

  // A pane of the open file follows every Save of the main pane.
  function watchBase(pane) {
    var h = window.hubViewer;
    if (!h || h.id() === null || String(pane.documentId) !== String(h.id())) { return; }
    var seen = h.base();
    pane.watch = setInterval(function () {
      var base = h.base();
      if (base === seen) { return; }
      seen = base;
      var page = pane.object.page;
      pane.seq += 1;
      if (pane.aborter) { pane.aborter.abort(); }
      dropDocument(pane);
      load(pane, page).catch(function (error) { showFailed(pane, error); });
    }, WATCH_MS);
  }

  function destroy(pane) {
    pane.destroyed = true; pane.seq += 1;
    clearInterval(pane.watch); clearTimeout(pane.scrollTimer); clearTimeout(pane.sizeTimer);
    if (pane.sizer) { pane.sizer.disconnect(); }
    if (pane.aborter) { pane.aborter.abort(); }
    window.removeEventListener("keydown", pane.keyHandler, true);
    dropDocument(pane);
    [pane.parts.bar, pane.parts.loading, pane.parts.viewer].forEach(function (part) { part.remove(); });
  }

  function open(container, options) {
    var o = options || {}, percent = Number(o.zoom);
    if (!lib() || !(container instanceof window.Element)) { return Promise.reject(new Error("no library")); }
    var pane = { documentId: String(o.documentId), options: o, doc: null, task: null, first: null, records: [],
      scale: 1, seq: 0, destroyed: false, aborter: null, watch: null, scrollTimer: null, sizeTimer: null,
      sizer: null, parts: null, keyHandler: null, object: null };
    pane.object = { kind: "pdf", app: null, pdfDocument: null, documentId: pane.documentId, version: null,
      page: Math.max(1, Math.round(Number(o.page)) || 1), pagesCount: 0, container: null, index: null, size: 0,
      zoom: o.zoom === "page" ? "page" : (percent >= 25 && percent <= 400 ? Math.round(percent) : "width"),
      goTo: function (n) { goTo(pane, n); }, zoomTo: function (value) { zoomTo(pane, value); },
      destroy: function () { destroy(pane); } };
    pane.parts = build(container, pane);
    pane.object.container = pane.parts.viewer;
    pane.keyHandler = function (event) { onKey(pane, event); };
    window.addEventListener("keydown", pane.keyHandler, true);
    return load(pane, pane.object.page).then(function (object) {
      watchSize(pane);
      watchBase(pane);
      return object;
    }, function (error) {
      if (error && error.message === "stalled") { showLine(pane, STALLED, true); watchBase(pane); return pane.object; }
      destroy(pane);
      throw error;
    });
  }

  window.hubPanePdf = Object.freeze({ open: open, LARGE: LARGE });
}());
