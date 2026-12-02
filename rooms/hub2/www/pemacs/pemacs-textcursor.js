// rooms/hub2/www/pemacs/pemacs-textcursor.js — Keyboard mode: a cursor on a word of the page moved from the keyboard, a mark, the marked words as the document's selection.
// Word rectangles through hubShapes.pointer; host members guarded.
// The mode lives in the boxes' edit mode of the primary pane at rotation 0; keyboard.toggle starts and stops it and sets
// hubKeys.mode("keyboard"). Page text: getTextContent items (span index `i`) through hubTextLines.page, cached per page;
// the file is scanned in chunks and hubTextLines.furniture flags repeated lines `skip`. A word's rectangle is a Range
// over its text-layer spans (else the items' own geometry). div.hub-textcursor and div.hub-textmark sit in the page's
// box layer; while a mark stands the marked runs are the document's selection (Ctrl+C copies them).
// API window.hubTextCursor (frozen): start(), stop(), isOn(), position(), mark(), modeChanged(mode), modelOf(page),
// rectOf(position), draw(one), focusLayer(), place(position, scroll) -> Promise<bool>, setMark(position|null) -> bool,
// runs(from, to) -> [{page, line, from, to}], layout(page, runs, one, options), onMove(fn) -> unsubscribe, skipped().
// Reads hubViewer (app, say, id), hubKeys (on, mode, run), hubBoxes (pageView, layerOf, editor, boxes, mode, settings;
// setMode and document when present), hubTextLines, hubShapes (pointer, bounds, round4), hubRegion.pageOf,
// hubTextCursorBar, hubTextDraw, hubTextShape, hubTextScreen, hubPanes.onPageRendered. Posts nothing; stores nothing.
// createElement and textContent only; ES2017.

(function () {
  "use strict";

  var hub = window.hubViewer;
  if (!hub || !window.hubKeys) { return; }

  var UPRIGHT = "Turn the page upright first.", COARSE = "Keyboard mode needs a keyboard.", NO_TEXT = "No text on this page.";
  var NO_RENDER = "The page did not render.", FIRST = "First word of the file.", LAST = "Last word of the file.";
  var SKIPPED_ONE = " repeated line skipped.", SKIPPED_MANY = " repeated lines skipped.";
  var SKIP = 3, RENDER_MS = 3000, POLL_MS = 100, CHUNK = 5;
  var MOVES = { next: "next-line", previous: "previous-line", forward: "forward", back: "back", start: "start", end: "end",
    paragraph_next: "paragraph-next", paragraph_previous: "paragraph-previous" };
  var DIR = { next: 1, forward: 1, paragraph_next: 1, previous: -1, back: -1, paragraph_previous: -1, start: 0, end: 0 };
  var st = { on: false, starting: false, lastMode: null, point: null, mark: null, last: null, models: new Map(), loaded: new Map(),
    cursor: null, marks: [], listening: false, layered: new Set(), skipped: 0, scanned: null, done: null, said: null, mirrored: false, movers: [] };

  function host() { return window.hubBoxes || null; }
  function bar() { return window.hubTextCursorBar || null; }
  function app() { return hub.app(); }
  function lines() { return window.hubTextLines; }
  function say(text, cls) { hub.say(text, cls || ""); }
  function coarse() { return window.matchMedia("(pointer: coarse)").matches; }
  function rotated() { var a = app(); return !!a && !!a.pdfViewer && (Number(a.pdfViewer.pagesRotation) || 0) !== 0; }
  function pageCount() { var a = app(); return a && a.pdfDocument ? a.pdfDocument.numPages : 0; }
  function currentPage() { var a = app(); return a && a.page ? Number(a.page) : 1; }
  function pageOfPoint() { return st.point ? st.point.page : currentPage(); }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function at(page, line, word, goal) { return { page: page, line: line, word: word, goal: goal }; }
  function before(a, b) { return a.page < b.page || (a.page === b.page && (a.line < b.line || (a.line === b.line && a.word <= b.word))); }
  function ordered(a, b) { return before(a, b) ? [a, b] : [b, a]; }
  function usable(entry) { return !!entry && entry.words.length > 0 && entry.skip !== true; }   // a skipped entry is passed over
  function firstOf(page, model) {
    for (var i = 0; i < model.lines.length; i += 1) { if (usable(model.lines[i])) { return at(page, i, 0); } }
    return null;
  }
  function lastOf(page, model) {
    for (var i = model.lines.length - 1; i >= 0; i -= 1) { if (usable(model.lines[i])) { return at(page, i, model.lines[i].words.length - 1); } }
    return null;
  }
  function holds(model, position) { var line = model && position ? model.lines[position.line] : null; return !!line && !!line.words[position.word]; }

  // --- the model of a page (through hubTextLines; cached per page for the file's session) ------------------
  function fileKey() {   // the open file and its version: a new version reads its pages again
    var store = window.pemacsStore, d = store && typeof store.document === "function" ? store.document() : null;
    if (d && (d.key || d.id !== null)) { return String(d.key || d.id) + "|" + String(d.version === null || d.version === undefined ? "" : d.version); }
    return typeof hub.id === "function" ? String(hub.id()) : "file";
  }
  function keyOf(page) { return fileKey() + ":" + page; }
  function loaded(page) { return st.loaded.get(keyOf(page)) || null; }   // {model, spans} once the promise resolved
  function pdfPage(page) {
    if (window.hubRegion && typeof window.hubRegion.pageOf === "function") { return window.hubRegion.pageOf(page).then(function (p) { return p.pdfPage; }); }
    var a = app(); return a && a.pdfDocument ? a.pdfDocument.getPage(page) : Promise.reject(new Error("no file"));
  }
  function modelOf(page) {
    var key = keyOf(page);
    if (!st.models.has(key)) {
      var promise = pdfPage(page).then(function (p) {
        var base = p.getViewport({ scale: 1, rotation: 0 }), view = p.getViewport({ scale: 1 });   // view: the page's own /Rotate
        return p.getTextContent().then(function (content) {
          // The i-th span with text of the text layer is the i-th item with a non-empty str.
          var items = (content.items || []).filter(function (item) { return typeof item.str === "string" && item.str !== ""; })
            .map(function (item, i) {
              var t = Array.isArray(item.transform) ? item.transform : [1, 0, 0, 1, 0, 0];
              return { str: item.str, x: t[4], y: t[5], w: Number(item.width) || 0, h: Number(item.height) || 0, size: Math.hypot(t[2], t[3]), i: i };
            });
          var model = lines().page({ width: base.width, height: base.height, items: items });
          st.loaded.set(key, { model: model, spans: items.length, view: view });
          return model;
        });
      });
      promise.catch(function () { st.models.delete(key); });
      st.models.set(key, promise);
    }
    return st.models.get(key);
  }

  // --- the furniture table: the repeated lines of the file flagged `skip`, in memory only -----------------
  function textOf(entry) { return entry.words.map(function (w) { return w.text; }).join(" ").replace(/\d/g, "#"); }   // the engine's key
  // Every loaded model of the file through hubTextLines.furniture; the flags only grow; the places counted per key.
  function flag() {
    var prefix = fileKey() + ":", entries = [], keyed = new Map(), places = 0;
    st.loaded.forEach(function (entry, key) { if (key.indexOf(prefix) === 0) { entries.push(entry); } });
    var models = entries.map(function (e) { return { height: e.model.height, lines: e.model.lines }; });
    lines().furniture(models).forEach(function (list, k) {
      list.forEach(function (index) {
        var line = entries[k].model.lines[index], key = textOf(line); line.skip = true;
        keyed.set(key, (keyed.get(key) || []).concat([{ y: line.y, h: models[k].height }]));
      });
    });
    keyed.forEach(function (ys) {   // by y, as the engine chains: a new place past FURNITURE_Y × the height from the place's first
      ys.sort(function (a, b) { return a.y - b.y; }).reduce(function (first, m) { if (first && m.y - first.y <= lines().FURNITURE_Y * first.h) { return first; } places += 1; return m; }, null);
    });
    st.skipped = Math.max(st.skipped, places);
  }
  function read(page) { return modelOf(page).then(null, function () { return null; }); }   // a page that fails is left out
  function around(page) {   // three consecutive pages including this one, read and flagged before the first point (files of three or more pages)
    var n = pageCount(), first = Math.min(Math.max(1, page - 1), n - 2);
    return n < 3 ? Promise.resolve() : Promise.all([first, first + 1, first + 2].map(read)).then(flag);
  }
  // The rest of the file in chunks of CHUNK pages (setTimeout(0) between), once per file version; flag()
  // after a chunk and at the end, then the sentence once per file while the mode is on (else at its next start).
  function tell(file) { if (st.on && st.done === file && st.skipped > 0 && st.said !== file) { st.said = file; say(st.skipped + (st.skipped === 1 ? SKIPPED_ONE : SKIPPED_MANY)); } }
  function scan() {
    var file = fileKey(), n = pageCount(), page = 1;
    if (n < 3) { return; }
    if (st.scanned === file) { tell(file); return; }
    st.scanned = file;
    (function step() {
      var chunk = [];
      while (chunk.length < CHUNK && page <= n) { if (!loaded(page)) { chunk.push(page); } page += 1; }
      if (fileKey() !== file) { return; }      // another file meanwhile: its own start scans it
      if (chunk.length) { Promise.all(chunk.map(read)).then(function () { flag(); window.setTimeout(step, 0); }); return; }
      flag(); st.done = file; tell(file);
    }());
  }

  // --- the rectangle of a word -----------------------------------------------------------------------------
  function pageDiv(page) { var h = host(), view = h ? h.pageView(page) : null; return view && view.div ? view.div : null; }
  // The text node and offset of a character offset in a span, through its text nodes (a find highlight splits them).
  function textAt(span, offset, end) {
    var walk = document.createTreeWalker(span, NodeFilter.SHOW_TEXT), node, left = offset, last = null;
    while ((node = walk.nextNode())) {
      if (left < node.data.length || (end && left === node.data.length)) { return { node: node, offset: left }; }
      left -= node.data.length; last = node;
    }
    return last ? { node: last, offset: last.data.length } : null;
  }
  // The text layer's spans with text, in document order (a .markedContent wrapper or a highlight is not one).
  function spansOf(page) {
    var div = pageDiv(page), layer = div ? div.querySelector(".textLayer") : null;
    if (!layer) { return null; }
    return Array.from(layer.querySelectorAll("span")).filter(function (span) {
      var parent = span.parentNode;
      return !span.classList.contains("markedContent") && span.textContent !== ""
        && (parent === layer || (parent.classList && parent.classList.contains("markedContent")));
    });
  }
  function union(rects) {
    var l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
    rects.forEach(function (x) { l = Math.min(l, x.l); t = Math.min(t, x.t); r = Math.max(r, x.l + x.w); b = Math.max(b, x.t + x.h); });
    return rects.length ? { l: l, t: t, w: r - l, h: b - t } : null;
  }
  function asRect(client) { return { l: client.left, t: client.top, w: client.width, h: client.height }; }
  // Without a text layer: the word's place from its items (PDF points, y up) through the page's displayed viewport
  // (its viewBox origin and own /Rotate) in fractions of the page, from the entry's bottom to its top.
  function itemRect(entry, line, word) {
    var first = line.items[word.items[0]], last = line.items[word.items[word.items.length - 1]], v = entry.view;
    var l = first.x + (first.str.length ? first.w * word.from / first.str.length : 0);
    var r = Math.max(l, last.x + (last.str.length ? last.w * word.to / last.str.length : last.w));
    var p = v.convertToViewportPoint(l, line.bottom), q = v.convertToViewportPoint(r, line.top);
    return { l: Math.min(p[0], q[0]) / v.width, t: Math.min(p[1], q[1]) / v.height, w: Math.abs(q[0] - p[0]) / v.width, h: Math.abs(q[1] - p[1]) / v.height };
  }
  // The word's spans (the first and the last) and its ends as text nodes; null before the text layer stands.
  function endsOf(page, line, word) {
    var entry = loaded(page), spans = entry ? spansOf(page) : null;
    var a = spans ? spans[line.items[word.items[0]].i] : null, b = spans ? spans[line.items[word.items[word.items.length - 1]].i] : null;
    if (!a || !b) { return null; }
    var s = spans.length === entry.spans ? textAt(a, word.from, false) : null, e = s ? textAt(b, word.to, true) : null;
    return { a: a, b: b, s: s, e: e };
  }
  function rectOf(position) {
    var entry = position ? loaded(position.page) : null, line = entry ? entry.model.lines[position.line] : null;
    var word = line ? line.words[position.word] : null, ends = word ? endsOf(position.page, line, word) : null, rect = null, range;
    if (!word) { return null; }
    if (!ends) { return itemRect(entry, line, word); }    // no text layer, no spans yet, or an index past the last span
    if (ends.s && ends.e) {     // the counts agree: the Range over the word's offsets in its spans
      range = document.createRange();
      range.setStart(ends.s.node, ends.s.offset);
      range.setEnd(ends.e.node, ends.e.offset);
      rect = union(Array.from(range.getClientRects()).map(asRect).filter(function (x) { return x.w > 0 && x.h > 0; }));   // empty rects (a node edge) left out
    }
    if (!rect) { rect = union([asRect(ends.a.getBoundingClientRect()), asRect(ends.b.getBoundingClientRect())]); }
    return fractions(pageDiv(position.page), rect);
  }
  // Client pixels -> unrotated page fractions over the page's .canvasWrapper (the mode runs at rotation 0 only).
  function fractions(div, rect) {
    var s = window.hubShapes, wrapper = div ? div.querySelector(".canvasWrapper") || div : null, a, b, l, t;
    if (!wrapper || !s) { return null; }
    a = s.pointer(wrapper, rect.l, rect.t, 0); b = s.pointer(wrapper, rect.l + rect.w, rect.t + rect.h, 0);
    l = s.round4(a[0]); t = s.round4(a[1]);
    return { l: l, t: t, w: Math.max(0.0001, s.round4(b[0] - a[0])), h: Math.max(0.0001, s.round4(b[1] - a[1])) };
  }
  function runRect(page, run) {   // the union of a run's words
    var rects = [];
    for (var w = run.from; w <= run.to; w += 1) { var r = rectOf(at(page, run.line, w)); if (r) { rects.push(r); } }
    return union(rects);
  }

  // --- the elements and the mirror -------------------------------------------------------------
  function element(cls, rect) {
    var node = make("div", { "class": cls });
    node.style.left = rect.l * 100 + "%"; node.style.top = rect.t * 100 + "%";
    node.style.width = rect.w * 100 + "%"; node.style.height = rect.h * 100 + "%";
    return node;
  }
  // The runs between two positions over the pages whose model is loaded: [{page, line, from, to}]; without
  // arguments from the mark (the point without one) to the point; skipped entries honoured here and in the engine.
  function runs(from, to) {
    var a0 = from || st.mark || st.point, b0 = to || st.point;
    if (!a0 || !b0) { return []; }
    var pair = ordered(a0, b0), a = pair[0], b = pair[1], out = [];
    for (var p = a.page; p <= b.page; p += 1) {
      var entry = loaded(p), start = entry ? (p === a.page ? a : firstOf(p, entry.model)) : null, end = entry ? (p === b.page ? b : lastOf(p, entry.model)) : null;
      if (!start || !end) { continue; }
      lines().runs(entry.model, start, end).forEach(function (run) { out.push({ page: p, line: run.line, from: run.from, to: run.to }); });
    }
    return out;
  }
  function inField() { var e = document.activeElement; return !!e && (e.tagName === "INPUT" || e.tagName === "TEXTAREA" || e.isContentEditable === true); }
  function editorNone() { var a = app(); return !!a && !!a.pdfViewer && Number(a.pdfViewer.annotationEditorMode) === 0; }   // pdf.js's NONE
  function clearMirror() { if (st.mirrored) { if (!inField()) { window.getSelection().removeAllRanges(); } st.mirrored = false; } }
  // The marked runs as the document's selection: one Range per run on a rendered page; a browser that keeps one
  // range gets the first run's start to the last run's end. Never while a field is active (the user's caret stays)
  // or pdf.js's editor mode is not NONE (the highlight mode would write a highlight for it: the mirror is cleared).
  function mirror() {
    if (!editorNone()) { clearMirror(); return; }
    if (!st.on || !st.mark || inField()) { return; }
    var sel = window.getSelection(), ranges = [];
    sel.removeAllRanges();
    runs().forEach(function (run) {
      var entry = loaded(run.page), line = entry.model.lines[run.line], first = line.words[run.from], last = line.words[run.to];
      var s = endsOf(run.page, line, first), e = endsOf(run.page, line, last), range;
      if (!s || !s.s || !e || !e.e) { return; }
      range = document.createRange(); range.setStart(s.s.node, s.s.offset); range.setEnd(e.e.node, e.e.offset);
      ranges.push(range); sel.addRange(range);
    });
    if (ranges.length && sel.rangeCount < ranges.length) {
      var tail = ranges[ranges.length - 1];
      sel.setBaseAndExtent(ranges[0].startContainer, ranges[0].startOffset, tail.endContainer, tail.endOffset);
    }
    st.mirrored = true;
  }
  function paint(scroll) {   // the cursor and the marks drawn again on their pages' layers
    var h = host();
    if (st.cursor) { st.cursor.remove(); st.cursor = null; }
    st.marks.forEach(function (node) { node.remove(); }); st.marks = [];
    if (!st.on || !h) { update(); return; }
    var rect = rectOf(st.point), layer = st.point ? h.layerOf(st.point.page) : null;
    if (rect && layer) {
      st.cursor = layer.appendChild(element("hub-textcursor", rect));
      if (scroll) { st.cursor.scrollIntoView({ block: "nearest" }); }
    }
    (st.mark ? runs() : []).forEach(function (run) {
      var l = h.layerOf(run.page), r = runRect(run.page, run);
      if (l && r) { st.marks.push(l.appendChild(element("hub-textmark", r))); }
    });
    update(); mirror();
  }
  function rendered(page) { var spans = spansOf(page); return !!spans && (spans.length > 0 || st.layered.has(keyOf(page))); }
  function waitRender(page) {   // the text layer of the page, after textlayerrendered or a poll of at most 3 s
    return new Promise(function (resolve) {
      var started = Date.now();
      (function look() {
        if (rendered(page)) { resolve(true); } else if (Date.now() - started > RENDER_MS) { resolve(false); } else { window.setTimeout(look, POLL_MS); }
      }());
    });
  }
  function onTextLayer(event) { if (event && event.pageNumber) { st.layered.add(keyOf(event.pageNumber)); } if (st.on) { paint(false); } }
  function onRotation() { if (st.on) { stop(); say(UPRIGHT, "refused"); } }   // pdf.js's own r turns the page
  function onEditorMode(event) { if (event && Number(event.mode) !== 0) { clearMirror(); } }   // left NONE: no selection of the hub's stays
  function listen() {
    var a = app();
    if (st.listening || !a || !a.eventBus) { return; }
    st.listening = true;
    a.eventBus.on("textlayerrendered", onTextLayer);
    a.eventBus.on("rotationchanging", onRotation);
    a.eventBus.on("annotationeditormodechanged", onEditorMode);
  }
  function setPoint(position, scroll) {
    var a = app(), pair, p;
    st.point = position; st.last = position;
    if (scroll === "page" && a && a.pdfViewer && a.pdfViewer.currentPageNumber !== position.page) { a.pdfViewer.currentPageNumber = position.page; }
    if (st.mark && st.mark.page !== position.page) {      // the pages between load, then the marks show
      pair = ordered(st.mark, position);
      for (p = pair[0].page; p <= pair[1].page; p += 1) { if (!loaded(p)) { modelOf(p).then(function () { paint(false); }, function () { /* no text */ }); } }
    }
    if (!rendered(position.page) && a && a.pdfViewer) {
      a.pdfViewer.currentPageNumber = position.page;
      waitRender(position.page).then(function (ok) { if (st.on && !ok) { say(NO_RENDER, "refused"); } paint(true); });
    }
    paint(scroll);
    st.movers.slice().forEach(function (fn) { fn(at(position.page, position.line, position.word)); });
    return true;
  }

  // --- the start: under the selected box, else the last place, else the first word of the page in view ---
  function geometryOf(box) { return typeof box.geometry === "string" ? JSON.parse(box.geometry) : box.geometry; }
  function under(page, model, b) {   // the word whose rectangle holds the corner, else the first word of the line whose band holds it
    var found = null;
    model.lines.forEach(function (line, li) {
      if (!usable(line)) { return; }
      line.words.forEach(function (word, wi) {
        var r = found ? null : rectOf(at(page, li, wi));
        if (r && b.l >= r.l && b.l <= r.l + r.w && b.t >= r.t && b.t <= r.t + r.h) { found = at(page, li, wi); }
      });
    });
    model.lines.forEach(function (line, li) {
      var top = 1 - (line.y + line.h) / model.height, h = line.h / model.height;
      if (!found && usable(line) && b.t >= top - 0.25 * h && b.t <= top + 1.25 * h) { found = at(page, li, 0); }
    });
    return found;
  }
  function startPoint() {
    var h = host(), editor = h.editor(), ids = editor ? editor.selected() : [];
    var box = ids.length ? h.boxes().filter(function (x) { return x.id === ids[ids.length - 1]; })[0] || null : null;
    var page = box ? Number(box.page) : st.last ? st.last.page : currentPage();
    if (window.hubTextScreen) { return around(page).then(function () { return window.hubTextScreen.startAt(st.last, box); }); }   // the band's rule
    return around(page).then(function () { return modelOf(page); }).then(function (model) {
      var last = st.last;
      if (!firstOf(page, model)) { return null; }     // no text, or every entry a repeated line
      if (box) { return under(page, model, window.hubShapes.bounds(geometryOf(box))) || firstOf(page, model); }
      if (last && last.page === page && usable(model.lines[last.line]) && holds(model, last)) { return last; }
      return firstOf(page, model);
    });
  }

  // --- start, stop, the mode's changes; the bar through pemacs-textcursor-bar.js --------------------------
  function pressed() {   // the Boxes tab's Keyboard toggle
    var bar = document.getElementById("hubBoxesBar"), list = bar ? Array.prototype.slice.call(bar.querySelectorAll('[data-hub-action="keyboard.toggle"]')) : [];
    var button = document.getElementById("hubBoxKeyboard");
    if (button && list.indexOf(button) === -1) { list.push(button); }
    list.forEach(function (one) { one.setAttribute("aria-pressed", String(st.on)); });
  }
  function focusLayer() {     // a stale point's layer may be gone: the page in view's then
    var h = host(), layer = h ? h.layerOf(pageOfPoint()) || h.layerOf(currentPage()) : null;
    if (layer) { layer.focus({ preventScroll: true }); }
  }
  function show() { if (bar()) { bar().show(); } update(); }
  function hide() { if (bar()) { bar().hide(); } }
  function update() {   // the place (the row) and whether a mark stands, through the bar sibling
    var p = st.on ? st.point : null, entry = p ? loaded(p.page) : null, line = entry ? entry.model.lines[p.line] : null;
    if (bar()) { bar().update(line ? "p. " + p.page + " · line " + (line.row + 1) + " · word " + (p.word + 1) : "", !!(st.on && st.mark)); }
  }
  function start() {
    var h = host(), a = app();
    if (st.on || st.starting || !h || !a || !a.pdfDocument || !lines()) { return false; }
    if (typeof h.document === "function" && !h.document()) { return false; }
    if (coarse()) { say(COARSE, "refused"); return false; }
    if (rotated()) { say(UPRIGHT, "refused"); return false; }
    st.starting = true;      // the refresh that setMode causes re-enters through modeChanged: it starts nothing
    try {
      if (h.mode() !== "edit") { if (typeof h.setMode === "function") { h.setMode("edit"); } else { window.hubKeys.run("boxes.edit"); } }
      if (h.mode() !== "edit") { return false; }
      window.hubKeys.mode("keyboard");
      st.on = true; st.mark = null;
      listen(); show(); pressed();
      startPoint().then(function (position) {
        if (!st.on) { return; }
        if (position) { setPoint(position, true); focusLayer(); } else { say(NO_TEXT, "refused"); update(); }
        scan();
      }, function () { if (st.on) { say(NO_RENDER, "refused"); } });
      focusLayer();
    } finally { st.starting = false; }
    return true;
  }
  function stop() {
    if (!st.on) { return; }
    st.on = false; st.mark = null; clearMirror();
    if (window.hubKeys.mode() === "keyboard") { window.hubKeys.mode(null); }   // never another script's mode
    hide(); paint(false); pressed();
    st.movers.slice().forEach(function (fn) { fn(null); });
  }
  function settingOn() { var h = host(); return !!h && h.settings().keyboard_with_edit === true; }
  // The boxes' bar calls it on every refresh; only a change of the mode acts (a refresh after Esc starts nothing).
  function modeChanged(mode) {
    if (mode === st.lastMode) { return; }
    st.lastMode = mode;
    if (mode === "edit") { if (!st.on && settingOn() && !coarse()) { start(); } } else if (st.on) { stop(); }
  }

  // --- moving, the mark, the drawing through pemacs-textdraw.js ------------------------
  function endOf(page, model, where) { return where === "last" ? lastOf(page, model) : firstOf(page, model); }
  function goPage(from, dir, where) {   // the neighbouring page with text, at most SKIP pages on
    var page = from + dir, tries = 0;
    function attempt() {
      var fresh = !loaded(page);
      if (page < 1 || page > pageCount()) { say(dir > 0 ? LAST : FIRST); return Promise.resolve(false); }
      return modelOf(page).then(function (model) {
        if (fresh) { flag(); }     // a page a move loads before the scan reaches it
        if (firstOf(page, model)) { return setPoint(endOf(page, model, where), "page"); }
        if (tries === 0) { say(NO_TEXT, "refused"); }
        tries += 1; page += dir;
        return tries < SKIP ? attempt() : false;
      }, function () { say(NO_RENDER, "refused"); return false; });
    }
    return attempt();
  }
  function mover(name) {
    return function () {
      if (!st.on) { return false; }
      var entry = st.point ? loaded(st.point.page) : null, next = entry ? lines().move(entry.model, st.point, MOVES[name]) : null;
      if (next) { setPoint(at(st.point.page, next.line, next.word, next.goal), true); }
      else if (DIR[name] !== 0) { goPage(pageOfPoint(), DIR[name], DIR[name] > 0 ? "first" : "last"); }
      return true;
    };
  }
  function pager(dir) { return function () { if (!st.on) { return false; } goPage(pageOfPoint(), dir, "first"); return true; }; }
  function shaped(name) { var s = window.hubTextShape; return st.on && !!s && s.key(name) === true; }   // a held shape took the key
  function markHere() { if (!st.on) { return false; } if (shaped("mark")) { return true; } if (st.point) { setMark(st.point); } return true; }   // keyboard.mark (Space)
  function owned() {   // a half-drawn shape owns its Esc
    var editor = host() ? host().editor() : null;
    return !!editor && editor.isDrawing();
  }
  function leave() {   // Esc: the window O opened closes, a held shape takes it, the mark drops, else the mode ends
    if (!st.on || owned()) { return false; } if (window.hubTextScreen && window.hubTextScreen.closeOptions()) { return true; } if (shaped("leave")) { return true; }
    if (st.mark) { setMark(null); } else { stop(); } return true; }
  function draw(one) { return window.hubTextDraw ? window.hubTextDraw.draw(one) : Promise.resolve([]); }

  // --- the Edit Mode's names  -------------------------------------------------
  function place(position, scroll) {   // the point set on a position of a page whose model loads if needed; false when it has no such word
    if (!position) { return Promise.resolve(false); }
    return modelOf(position.page).then(function (model) {
      if (!holds(model, position)) { return false; }
      setPoint(at(position.page, position.line, position.word, position.goal), scroll); return true;
    }, function () { return false; });
  }
  function setMark(position) {   // null drops the mark (the mirror cleared); else the mark on a word of a loaded page
    var entry = position ? loaded(position.page) : null;
    if (position === null) { st.mark = null; clearMirror(); paint(false); return true; }
    if (!entry || !holds(entry.model, position)) { return false; }
    st.mark = at(position.page, position.line, position.word); paint(false); return true;
  }
  function layout(page, pageRuns, one, options) { return window.hubTextDraw ? window.hubTextDraw.layout(page, pageRuns, one, options) : Promise.resolve([]); }
  function onMove(fn) {   // fn(position) after every setPoint, fn(null) at stop; the answer unsubscribes
    if (typeof fn !== "function") { return function () {}; }
    st.movers.push(fn);
    return function () { var k = st.movers.indexOf(fn); if (k !== -1) { st.movers.splice(k, 1); } };
  }

  // --- the keys and the renders ----------------------------------------------------------------------------
  window.hubKeys.on("keyboard.toggle", function () { if (st.on) { stop(); return true; } return start(); });
  window.hubKeys.on("keyboard.next", mover("next"));
  window.hubKeys.on("keyboard.previous", mover("previous"));
  window.hubKeys.on("keyboard.forward", mover("forward"));
  window.hubKeys.on("keyboard.back", mover("back"));
  window.hubKeys.on("keyboard.start", mover("start"));
  window.hubKeys.on("keyboard.end", mover("end"));
  window.hubKeys.on("keyboard.paragraph_next", mover("paragraph_next"));
  window.hubKeys.on("keyboard.paragraph_previous", mover("paragraph_previous"));
  window.hubKeys.on("keyboard.page_next", pager(1));
  window.hubKeys.on("keyboard.page_previous", pager(-1));
  window.hubKeys.on("keyboard.mark", markHere);
  window.hubKeys.on("keyboard.draw", function () { if (!st.on || owned()) { return false; } if (shaped("draw")) { return true; } draw(false); return true; });
  window.hubKeys.on("keyboard.draw_one", function () { if (!st.on || owned()) { return false; } if (shaped("draw_one")) { return true; } draw(true); return true; });
  window.hubKeys.on("keyboard.leave", leave);
  if (window.hubPanes) { window.hubPanes.onPageRendered(function (pane) { if (st.on && pane && pane.kind === "app") { paint(false); } }); }

  window.hubTextCursor = Object.freeze({
    start: start, stop: stop, isOn: function () { return st.on; },
    position: function () { return st.on && st.point ? at(st.point.page, st.point.line, st.point.word) : null; },
    mark: function () { return st.on && st.mark ? at(st.mark.page, st.mark.line, st.mark.word) : null; },
    modeChanged: modeChanged, modelOf: modelOf, rectOf: rectOf, draw: draw, focusLayer: focusLayer,
    place: place, setMark: setMark, runs: runs, layout: layout, onMove: onMove, skipped: function () { return st.skipped; }
  });
}());
