// rooms/hub2/www/pemacs/pemacs-chart-box.js — the chart box: its key over the box, the Chart toggle, saving and removing a chart, the popover's chart line.
// Saves through hubBoxes.setChart(id, data|null); the key's place (over or beside) from hubBoxes.settings().beside; no Beside button; no form tool (the Box
// window calls hubChartWindow.open(id) and hubChartBox.remove(id) itself).
// A chart box is a box of kind "box" whose `chart` holds the chart JSON (app/pemacs/chart.py's shape).
// The toggle boxes.chart (the Boxes tab's Chart): while on, the next box of kind "box" drawn (hubBoxes.onBoxCreated)
// opens the Chart window for it and the toggle turns itself off; the tab's [data-hub-action="boxes.chart"] buttons get
// aria-pressed here.
// The key: at every onBoxDrawn of a box with a chart, at rotation 0, an svg.hub-chart-key child of the box's element
// (hubChartDraw.svg, the box's bounds as the viewBox); pemacs-charts.css shows it under hub-box-revealed or
// hub-chart-editing and hides it under the root's data-hub-chart-beside (synced from settings().beside).
// save(id, data) and remove(id) -> Promise<{ok, chart, before} | {ok: false, sentence}>: hubBoxes.setChart, then one
// undo step {id, kind: "chart", undo, redo} through hubBoxes.editor().push (each runs setChart again).
// The popover (hubBoxes.addPopoverTool): for a group with a chart, div.hub-chart-row with the chart's words; revealed
// and beside on a phone the key's ground view inside the row; revealed and over, the key at half opacity over the
// answer picture #hubBoxPicture. Asked or revealed in study mode with beside on (not on a phone), the Chart window
// opens beside in that state.
// The restore: charts of boxes that vanished are kept by page, number and geometry for the page's life; a box without a
// chart that reappears at such a place (an undo of a delete) gets it back through setChart without an undo step.
// API window.hubChartBox (frozen): toolOn(), setTool(on), data(id), save(id, data), remove(id), redraw(id),
// aspectOf(page), beside(), editing(id|null).
// Reads hubBoxes (boxes, settings, mode, tool/setTool when present, layerInfo, pageView, elementsOf, stateOf, groupOf,
// editor, setChart, say, onBoxDrawn, onBoxCreated, onChange, addPopoverTool), hubChartDraw, hubChartWindow, hubSheet.phone,
// hubKeys.on. Posts nothing itself; stores nothing. createElement and textContent only; style-property writes only; ES2017.

(function () {
  "use strict";

  var ON = "Chart on.", OFF = "Chart off.", SAVED = "Chart saved.", REMOVED = "Chart removed.";
  var NOT_SAVED = "Not saved: the chart was refused.";
  var BESIDE = "data-hub-chart-beside", EDITING = "hub-chart-editing";
  var tool = false, editingId = null, started = false;
  var known = new Map(), vanished = new Map(), pending = false;   // id -> {key, chart}; key -> chart
  var line = null, pic = { node: null, want: null, canvas: null };

  function host() { return window.hubBoxes || null; }
  function draw() { return window.hubChartDraw || null; }
  function win() { return window.hubChartWindow || null; }
  function phone() { return !!window.hubSheet && window.hubSheet.phone(); }
  function say(text, cls) { if (host()) { host().say(text, cls || ""); } }
  function r4(x) { return Math.round(Number(x) * 10000) / 10000; }
  function copy(value) { return value === null || value === undefined ? null : JSON.parse(JSON.stringify(value)); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) { node.className = cls; }
    if (text !== undefined) { node.textContent = text; }
    return node;
  }
  function boxOf(id) { var h = host(), n = Number(id); return h ? h.boxes().filter(function (b) { return b.id === n; })[0] || null : null; }
  function plain(box) { return !!box && (box.kind || "box") === "box"; }
  function words(chart) { return draw() ? draw().describe(chart || null) : ""; }

  // --- the page's measures --------------------------------------------------------------------------------------
  function ratio(dims) { return dims && dims.pageWidth > 0 && dims.pageHeight > 0 ? dims.pageWidth / dims.pageHeight : 0; }
  function aspectOf(page) {
    var h = host(), li = h ? h.layerInfo(page) : null, view, a = ratio(li && li.dims);
    if (!a && h) { view = h.pageView(page); a = ratio(view && view.viewport && view.viewport.rawDims); }
    return a || 0.7071;
  }
  function rotationOf(element, li, page) {
    if (li && typeof li.rotation === "number") { return li.rotation; }
    var layer = element && element.parentNode, own = host() ? (host().layerInfo(page) || {}).rotation : 0;
    return own || (layer && layer.getAttribute ? Number(layer.getAttribute("data-main-rotation")) || 0 : 0);
  }

  // --- beside: the setting, mirrored on the root for the stylesheet ---------------------------------------------
  function beside() { var h = host(); return !!h && (h.settings() || {}).beside === true; }
  function syncBeside() {
    var on = beside(), root = document.documentElement;
    if (on !== root.hasAttribute(BESIDE)) { if (on) { root.setAttribute(BESIDE, ""); } else { root.removeAttribute(BESIDE); } }
  }
  function ensure() {   // the known charts, once the host holds boxes
    var h = host();
    syncBeside();
    if (started || !h) { return; }
    started = true;
    h.boxes().forEach(function (b) { if (b.chart) { known.set(b.id, { key: keyOf(b), chart: b.chart }); } });
  }

  // --- the toggle -------------------------------------------------------------------------------------------------
  function toolOn() { return tool; }
  function paintTool() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-hub-action="boxes.chart"]'), function (b) {
      if (b.tagName === "BUTTON") { b.setAttribute("aria-pressed", String(tool)); }
    });
  }
  function setTool(on) {
    var h = host();
    if (!!on === toolOn()) { return; }
    tool = !!on;
    if (tool && h && typeof h.tool === "function" && h.tool() === "text" && typeof h.setTool === "function") { h.setTool("rect"); }   // a question box is never a chart box
    say(tool ? ON : OFF);
    paintTool();
  }
  function created(box) {
    if (!tool || !plain(box)) { return; }
    setTimeout(function () { if (win()) { win().open(box.id); } }, 0);   // after the host's own select of the drawn box
    setTool(false);                                                       // one shot
  }

  // --- the key over the box ----------------------------------------------------------------------------------------
  function drawKey(element, box, li) {
    var old = element.querySelector(":scope > svg.hub-chart-key"), d = draw(), a;
    ensure();
    if (old) { old.remove(); }
    if (editingId !== null && box.id === editingId) { element.classList.add(EDITING); }
    hidden(box);
    if (!box.chart || !d || rotationOf(element, li, box.page) !== 0) { return; }   // a turned page: nothing drawn
    a = ratio(li && li.dims) || aspectOf(box.page);
    element.appendChild(d.svg(d.shapes(box.chart, a), d.boundsOf(box, a), {}));
  }
  function hidden(box) {            // the window over a box drawn hidden again closes (a tap, Hide All), outside edit
    var w = win(), h = host();
    if (!w || !h || !w.isOpen() || w.boxId() !== box.id || w.state() === "edit" || h.mode() === "edit") { return; }
    if (h.stateOf(box.id) === "hidden") { w.close(); }
  }
  function elements(id) { var h = host(); return h && id !== null ? Array.prototype.slice.call(h.elementsOf(id) || []) : []; }
  function redraw(id) {
    var box = boxOf(id);
    if (!box) { return; }
    elements(box.id).forEach(function (element) { drawKey(element, box, null); });
  }
  function editing(id) {
    var next = id === null || id === undefined ? null : Number(id);
    elements(editingId).forEach(function (element) { element.classList.remove(EDITING); });
    editingId = next;
    elements(editingId).forEach(function (element) { element.classList.add(EDITING); });
  }

  // --- the store through the host, and the undo step ---------------------------------------------------------------
  function refusal(why) {
    var text = why && typeof why === "object" ? why.sentence : typeof why === "string" ? why : "";
    return { ok: false, sentence: text || NOT_SAVED, field: why && typeof why.field === "string" ? why.field : "" };
  }
  function send(id, chart) {
    var h = host(), box = boxOf(id), before = box && box.chart ? copy(box.chart) : null;
    if (!h || typeof h.setChart !== "function" || !box) { return Promise.resolve(refusal("")); }
    return Promise.resolve().then(function () { return h.setChart(box.id, chart ? copy(chart) : null); }).then(function (answer) {
      var stored = boxOf(id);
      if (answer && answer.ok === false) { return refusal(answer); }
      if (stored) {
        if (stored.chart) { known.set(stored.id, { key: keyOf(stored), chart: stored.chart }); } else { known.delete(stored.id); }
        redraw(stored.id);
      }
      return { ok: true, chart: stored && stored.chart ? stored.chart : copy(chart), before: before };
    }, function (why) { return refusal(why); });
  }
  function refreshWindow(id) { var w = win(); if (w && w.isOpen() && w.boxId() === Number(id)) { w.refresh(); } }
  function again(step, chart) {                                     // the step's id read when it runs (an undo may rename it)
    return send(step.id, chart).then(function (answer) {
      if (!answer.ok) { return Promise.reject(answer.sentence); }
      refreshWindow(step.id);
    });
  }
  function push(id, chart, before) {
    var h = host(), e = h ? h.editor() : null, step = { id: Number(id), kind: "chart" };
    step.undo = function () { return again(step, before); };
    step.redo = function () { return again(step, chart); };
    if (e && typeof e.push === "function") { e.push(step); }
  }
  function save(id, chart) {
    return send(id, chart).then(function (answer) {
      if (answer.ok) { push(id, answer.chart, answer.before); say(SAVED); }
      return answer;
    });
  }
  function remove(id) {
    return send(id, null).then(function (answer) {
      if (answer.ok) { push(id, null, answer.before); say(REMOVED); refreshWindow(id); } else { say(answer.sentence, "refused"); }
      return answer;
    });
  }
  function data(id) { var box = boxOf(id); return box && box.chart ? box.chart : null; }

  // --- the restore: the remembered chart of a vanished box, no undo step -------------------------------------------
  function keyOf(box) {
    var g = box.geometry || {}, list = Array.isArray(g.points) ? [].concat.apply([], g.points) : [g.l, g.t, g.w, g.h];
    return [box.page, box.number].concat(list.map(r4)).join("|");
  }
  function changed() {
    if (pending) { return; }
    pending = true;
    window.requestAnimationFrame(pass);                             // one change's boxes in one pass
  }
  function pass() {
    var h = host(), boxes = h ? h.boxes() : [], ids = {};
    pending = false;
    ensure();
    boxes.forEach(function (b) { ids[b.id] = true; });
    known.forEach(function (entry, id) { if (!ids[id]) { vanished.set(entry.key, entry.chart); known.delete(id); } });
    boxes.forEach(function (b) {
      var key = keyOf(b), chart;
      if (b.chart) { known.set(b.id, { key: key, chart: b.chart }); return; }
      if (!plain(b) || !vanished.has(key)) { return; }
      chart = vanished.get(key); vanished.delete(key);
      send(b.id, chart).then(function (answer) {
        if (answer.ok) { refreshWindow(b.id); } else if (!vanished.has(key)) { vanished.set(key, chart); }   // kept on a refusal
      });
    });
  }

  // --- the popover's chart line and the key over its picture -------------------------------------------------------
  function chartOf(members) { return (members || []).filter(function (b) { return !!(b && b.chart); })[0] || null; }
  function besideWindow(c, state) {
    var w = win();
    if (!c || !w || !beside() || phone()) { return; }               // on a phone the row shows the view
    w.open(c.id, { state: state }).then(function (opened) {
      if (opened && w.boxId() === c.id && state === "revealed") { w.showKey(c); }
    });
  }
  function outlineOf(box, a) {
    var g = box.geometry || {}, r = g.l + g.w, b = g.t + g.h;
    if (Array.isArray(g.points)) { return { type: "outline", points: g.points.map(function (p) { return [r4(p[0] * a), r4(p[1])]; }) }; }
    if (box.shape === "ellipse") { return { type: "ellipse", cx: r4((g.l + g.w / 2) * a), cy: r4(g.t + g.h / 2), rx: r4(g.w / 2 * a), ry: r4(g.h / 2) }; }
    return { type: "outline", points: [[r4(g.l * a), r4(g.t)], [r4(r * a), r4(g.t)], [r4(r * a), r4(b)], [r4(g.l * a), r4(b)]] };
  }
  function groundView(c) {
    var d = draw(), a = aspectOf(c.page), view = el("div", "hub-chart-view");
    if (d) { view.appendChild(d.svg(d.shapes(c.chart, a), d.boundsOf(c, a), { ground: true, outline: outlineOf(c, a) })); }
    return view;
  }
  function popoverTool(box, container, state) {
    var h = host(), c;
    ensure();
    line = null;
    c = box && h ? chartOf(h.groupOf(box.number)) : null;
    if (!c) { picture(null); return; }                              // a group without a chart: nothing drawn
    line = { box: box, container: container, state: state, c: c, row: null };
    if (h.mode() === "study") { try { besideWindow(c, state === "revealed" ? "revealed" : "asked"); } catch (error) { /* the line still draws */ } }
    drawRow();
  }
  function drawRow() {
    var row = el("div", "hub-chart-row");
    row.appendChild(el("span", "hub-chart-words", words(line.c.chart)));
    if (line.state === "revealed" && beside() && phone()) { row.appendChild(groundView(line.c)); }
    if (line.row && line.row.parentNode === line.container) { line.container.replaceChild(row, line.row); } else { line.container.appendChild(row); }
    line.row = row;
    picture(line.state === "revealed" && !beside() && line.c.page === line.box.page ? line : null);
  }
  function picture(want) {
    var node = document.getElementById("hubBoxPicture");
    pic.want = want;
    if (node && pic.node !== node) {                                // the picture's canvas comes after the tools draw
      pic.node = node;
      if (window.MutationObserver) { new MutationObserver(paintPicture).observe(node, { childList: true }); }
    }
    paintPicture();
  }
  function paintPicture() {
    var node = pic.node, want = pic.want, d = draw(), old, canvas, a, r, q, css, scale, svg, x, y;
    if (!node) { return; }
    old = node.querySelector(":scope > svg.hub-chart-on-picture");
    canvas = node.querySelector(":scope > canvas");
    if (!want || !d || !canvas || !canvas.region || !canvas.place || node.hidden) { if (old) { old.remove(); } pic.canvas = null; return; }
    if (old && pic.canvas === canvas) { return; }
    if (old) { old.remove(); }
    a = aspectOf(want.c.page); r = canvas.region; q = canvas.place;
    svg = d.svg(d.shapes(want.c.chart, a), { l: r.l * a, t: r.t, w: r.w * a, h: r.h }, { opacity: 0.5, className: "hub-chart-on-picture" });
    pic.canvas = canvas;
    node.appendChild(svg);
    css = parseFloat(canvas.style.width) || 0;
    scale = css > 0 && canvas.offsetWidth > 0 ? canvas.offsetWidth / css : 1;   // a canvas narrowed by max-width
    x = canvas.offsetParent === node ? canvas.offsetLeft + canvas.clientLeft : 0;
    y = canvas.offsetParent === node ? canvas.offsetTop + canvas.clientTop : 0;
    svg.style.left = r4(x + q.x * scale) + "px"; svg.style.top = r4(y + q.y * scale) + "px";
    svg.style.width = r4(q.w * scale) + "px"; svg.style.height = r4(q.h * scale) + "px";
  }
  // The popover's tool, called fn(box, container, state); a host that passes the container first is read the same.
  function popoverEntry(a, b, state) {
    try { if (a && a.nodeType === 1) { popoverTool(b, a, state); } else { popoverTool(a, b, state); } } catch (error) { /* the other tools still draw */ }
  }

  // --- the registrations --------------------------------------------------------------------------------------------
  window.hubChartBox = Object.freeze({
    toolOn: toolOn, setTool: setTool, data: data, save: save, remove: remove, redraw: redraw, aspectOf: aspectOf,
    beside: beside, editing: editing
  });
  if (window.hubKeys) {
    window.hubKeys.on("boxes.chart", function () { var h = host(); if (!h || h.mode() !== "edit") { return false; } setTool(!toolOn()); return true; });
  }
  if (window.hubBoxes) {
    window.hubBoxes.onBoxDrawn(drawKey);
    window.hubBoxes.onBoxCreated(created);
    window.hubBoxes.onChange(changed);
    window.hubBoxes.addPopoverTool(popoverEntry, { place: "question" });
  }
}());
