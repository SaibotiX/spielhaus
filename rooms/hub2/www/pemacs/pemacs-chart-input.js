// rooms/hub2/www/pemacs/pemacs-chart-input.js — the answer to a chart box before its key shows, and the Chart window's seam (Hidden Base, Set by Hand).
// Finished reveals through hubBoxes.reveal; short labels.
// The popover's tool (hubBoxes.addPopoverTool): the chart box is the tapped box when it carries `chart`, else its
// group's first member with one. Asked: an overlay div.hub-chart-input beside the box layer (placed in percent of the
// box's bounds by its style properties; svg.hub-chart-input-svg with a transparent rect taking the pointer) and div.hub-chart-panel:
// Answer By (the kind's ways from the chart's `ask`), the surface (a registered surface, or the typed table for
// "typed"), the readout and Finished. Revealed: the controls disabled, the answer dashed, the result line
// (data-hub-band), the legend "Yours · Key" and the table Name · Yours · Key. Answers are kept per box id in page memory
// and dropped when the box is neither asked nor revealed, study mode ends or the page turns.
// The seam mount(div, box, state, edit) (edit state only): Hidden Base (above 0, into edit.data.base) and Set by Hand
// (the kind's surface over the unmasked chart from the working copy; Use as the Key writes the series back, then
// edit.changed(); Cancel).
// API window.hubChartInput (frozen): parse (= hubChartScore.parse), addSurface(kind, surface) -> bool,
// mount(div, box, state, edit), answerOf(boxId), resultOf(boxId).
// Reads hubBoxes (boxes, layerOf, stateOf, mode, reveal, elementsOf, say, addPopoverTool, onChange, onBoxDrawn),
// hubChartBox (data, aspectOf), hubChartDraw, hubChartScore, hubViewer.app, hubSheet.phone, hubPanes.onPageRendered.
// Posts nothing; stores nothing; no key listener. createElement, createElementNS, textContent; style-property writes; ES2017.
(function () {
  "use strict";

  var SVG = "http://www.w3.org/2000/svg";
  var WAYS = { pie: [["taps", "Taps"], ["typed", "Typed"]],
    bars: [["drag", "Drag"], ["typed", "Typed"], ["ranks", "Ranks"]],
    lines: [["taps", "Taps"], ["draw", "Drawing"], ["typed", "Typed"]] };
  var UPRIGHT = "Turn the page upright first.", UNMARKED = "Not marked on the page.";
  var INVALID = "Not a number.", LEGEND = "Yours · Key", NOTHING = "Nothing entered.", BASE_WORDS = " % of the base";
  var WATCH = { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] };
  var kept = new Map(), surfaces = {}, keyMode = null;

  // --- small helpers ------------------------------------------------------------------------------------------------
  function host() { return window.hubBoxes || null; }
  function score() { return window.hubChartScore || null; }
  function make(tag, className, text, parent) {
    var element = document.createElement(tag);
    if (className) { element.className = className; }
    if (text) { element.textContent = text; }
    return parent ? parent.appendChild(element) : element;
  }
  function shape(tag, attributes) {
    var element = document.createElementNS(SVG, tag);
    Object.keys(attributes).forEach(function (name) { element.setAttribute(name, String(attributes[name])); });
    return element;
  }
  function button(text, className, parent, fn) {
    var made = make("button", "hub-action" + (className ? " " + className : ""), text, parent);
    made.type = "button";
    made.addEventListener("click", function (event) { event.stopPropagation(); fn(); });
    return made;
  }
  function clear(element) { while (element && element.firstChild) { element.removeChild(element.firstChild); } }
  function disable(root) { Array.prototype.forEach.call(root.querySelectorAll("input, select, button"), function (el) { el.disabled = true; }); }
  function num(x) { return typeof x === "number" && isFinite(x); }
  function blanks(n) { var out = []; for (var i = 0; i < n; i += 1) { out.push(null); } return out; }
  function tidy(x) { return num(x) ? Number(x.toPrecision(12)) : null; }   // exact below chart.py's VALUE_MAX (1e12)
  function refuse(text) { if (window.hubBoxes) { window.hubBoxes.say(text, "refused"); } }   // the one refusal helper
  function rotation() {
    var app = window.hubViewer && window.hubViewer.app ? window.hubViewer.app() : null;
    return app && app.pdfViewer ? Number(app.pdfViewer.pagesRotation) || 0 : 0;
  }
  function coarse() { return !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches); }
  function aspectOf(page) { var cb = window.hubChartBox; return (cb && cb.aspectOf(page)) || 0.7071; }
  function chartOf(box) { var cb = window.hubChartBox; return (cb && cb.data(box.id)) || box.chart || null; }
  function chartBoxOf(box) {        // the box itself when it carries a chart, else its group's first chart member
    var all = host().boxes(), own = all.filter(function (b) { return b.id === box.id; })[0] || box;
    return own.chart ? own : all.filter(function (b) { return b.number === own.number && !!b.chart; })[0] || null;
  }
  function baseOf(chart) { return num(chart.base) && chart.base !== 0 ? chart.base : null; }   // 0 is none, as the surfaces read it
  function format(v) { return score().format(num(v) ? v : null); }
  function withUnit(chart, v) { var word = score().unitWord(chart); return num(v) ? format(v) + (word ? " " + word : "") : format(null); }
  function ofBase(chart, v) { return num(v) ? format(v / baseOf(chart) * 100) + BASE_WORDS : format(null); }

  // --- the surfaces and the state `s` -------------------------------------------------------------------------------
  function addSurface(kind, surface) {
    if (!WAYS[kind] || surfaces[kind] || !surface || typeof surface.mount !== "function" || !Array.isArray(surface.ways)) { return false; }
    surfaces[kind] = surface;
    return true;
  }
  function surfaceOf(kind, way) { var one = surfaces[kind]; return one && one.ways.indexOf(way) !== -1 ? one : null; }
  function call(kind, name, s, extra) {
    var one = surfaces[kind];
    try { if (one && typeof one[name] === "function") { one[name](s, extra); } } catch (error) { /* the page goes on */ }
  }
  function firstWay(chart) {
    var ways = WAYS[chart.kind] || [];
    return ways.some(function (w) { return w[0] === chart.ask; }) ? chart.ask : ways.length ? ways[0][0] : "typed";
  }
  function fresh(chart) {
    var n = (chart.categories || []).length;
    return { values: chart.kind === "pie" ? [[]] : (chart.series || []).map(function () { return blanks(n); }), series: 0 };
  }
  function stateFor(box, chart, frame, mode, answer, way) {
    var s = { box: box, chart: chart, frame: frame, aspect: aspectOf(box.page),
      svg: null, panel: null, answer: answer, way: way, mode: mode, coarse: coarse(), viewBox: null, readout: null, drawn: null, final: false };
    s.primitives = function (data) { return window.hubChartDraw.shapes(data, s.aspect); };
    s.toLocal = function (event) {  // a pointer's clientX/Y in the viewBox's units: [x, y] with .x and .y
      var r = s.svg.getBoundingClientRect(), vb = s.viewBox, x = vb.l + (event.clientX - r.left) / (r.width || 1) * vb.w;
      var y = vb.t + (event.clientY - r.top) / (r.height || 1) * vb.h, point = [x, y];
      point.x = x; point.y = y;
      return point;
    };
    s.changed = function () { paint(s); };
    s.say = function (text) { if (s.readout) { s.readout.textContent = text || ""; } };
    s.refuse = refuse;
    return s;
  }

  // --- the overlay -------------------------------------------------------------------------------------------
  function percent(x) { return Math.round(x * 1000000) / 10000 + "%"; }
  function overlayFor(entry) {      // made at once, appended beside the boxes layer of the box's page; false while it is not drawn
    var layer = host().layerOf(entry.box.page), parent = layer ? layer.parentNode : null, b;
    if (!entry.div) {
      entry.div = make("div", "hub-chart-input");
      b = window.hubChartDraw.boundsOf(entry.box, 1);
      Object.assign(entry.div.style, { position: "absolute", left: percent(b.l), top: percent(b.t), width: percent(b.w), height: percent(b.h) });
      if (entry.s.coarse) { entry.div.setAttribute("data-hub-coarse", ""); }
      if (entry.s.final) { entry.div.classList.add("hub-chart-input-done"); }
    }
    if (!parent) { return false; }
    if (entry.div.parentNode !== parent) {
      parent.appendChild(entry.div);
      if (entry.s.mode === "ask") {
        if (entry.watcher) { entry.watcher.disconnect(); }
        entry.watcher = window.MutationObserver ? new MutationObserver(recheck) : null;
        if (entry.watcher) { entry.watcher.observe(parent, WATCH); }
      }
    }
    return true;
  }
  function freshSvg(entry) {        // a new svg on every mount: a surface's old listeners go with the old one
    var s = entry.s, vb = window.hubChartDraw.boundsOf(s.box, s.aspect);
    var svg = shape("svg", { "class": "hub-chart-input-svg", viewBox: [vb.l, vb.t, vb.w, vb.h].join(" "), preserveAspectRatio: "none", width: "100%", height: "100%" });
    svg.appendChild(shape("rect", { x: vb.l, y: vb.t, width: vb.w, height: vb.h, fill: "transparent" }));
    clear(entry.div); entry.div.appendChild(svg);
    s.svg = svg; s.viewBox = vb; s.drawn = null;
    paint(s);
  }
  function paint(s) {               // the answer through hubChartDraw's geometry, replaced on every change
    var old = s.drawn, made, className = s.final ? "hub-chart-answer hub-chart-answer-final" : "hub-chart-answer";
    if (!s.svg || !window.hubChartDraw || !score()) { return; }
    try {
      made = window.hubChartDraw.svg(window.hubChartDraw.shapes(score().answerData(s.chart, s.answer), s.aspect), s.viewBox, { className: className, opacity: 0.85 });
    } catch (error) { return; }
    ["x", "y", "width", "height"].forEach(function (n, k) { made.setAttribute(n, String([s.viewBox.l, s.viewBox.t, s.viewBox.w, s.viewBox.h][k])); });  // at the viewBox's corner, not (0, 0)
    if (old && old.parentNode === s.svg) { s.svg.replaceChild(made, old); } else { s.svg.appendChild(made); }
    s.drawn = made;
  }

  // --- the kept answers and the re-check ---------------------------------------------------------------------
  function drop(id) {
    var entry = kept.get(id);
    if (!entry) { return; }
    kept.delete(id);
    call(entry.s.chart.kind, "clear", entry.s);
    if (entry.watcher) { entry.watcher.disconnect(); }
    if (entry.div && entry.div.parentNode) { entry.div.parentNode.removeChild(entry.div); }
    if (entry.root && entry.root.isConnected) { disable(entry.root); }
  }
  function finish(entry) {          // the reveal, once: the result kept, the answer dashed, the overlay takes no pointer
    var s = entry.s;
    if (s.final) { return; }
    s.final = true;
    try { entry.result = score().score(s.chart, s.answer, { ranksOnly: s.way === "ranks" }); } catch (error) { entry.result = null; }
    if (entry.div) { entry.div.classList.add("hub-chart-input-done"); }
    paint(s);
    if (entry.root && entry.root.isConnected) { fill(entry, entry.root, entry.popBox); }   // Reveal all: the panel revealed
  }
  function recheck() {              // only the answers' overlays (mode "ask"); the key mode's is the chart window's
    var h = host(), turned = rotation() !== 0;     // a turned page: the overlays and the key mode go (the upright sentence)
    if (!h) { return; }
    kept.forEach(function (entry, id) {
      var now = h.stateOf(id);
      if ((now !== "asked" && now !== "revealed") || h.mode() !== "study" || turned || (now === "asked" && entry.s.final)) { drop(id); }
      else if (now === "revealed" && entry.div) { finish(entry); }
    });
    if (keyMode && (turned || !keyMode.seam.isConnected || h.mode() !== "edit")) { closeKey(); }
  }
  function putBack(_pane, page) {   // a page drawn again: its overlays back beside the fresh layer
    kept.forEach(function (entry) { if (entry.box.page === Number(page)) { overlayFor(entry); if (!entry.s.svg) { freshSvg(entry); } } });
    if (keyMode && keyMode.box.page === Number(page)) { overlayFor(keyMode); }
    recheck();
  }

  // --- the popover's tool -------------------------------------------------------------------------------------------
  function tool(box, container, state) {
    var h = host(), sc = score(), cbox, chart, frame, entry;
    if (!h || !sc || !window.hubChartDraw || !box || (state !== "asked" && state !== "revealed") || h.mode() !== "study") { return; }
    cbox = chartBoxOf(box); chart = cbox ? chartOf(cbox) : null;
    if (!chart) { return; }
    if (rotation() !== 0) { make("p", "hub-chart-hint", UPRIGHT, container); return; }
    frame = sc.frame(chart, aspectOf(cbox.page));
    if (!frame) { make("p", "hub-chart-hint", UNMARKED, container); return; }
    entry = kept.get(cbox.id);
    if (entry && state === "asked" && entry.s.final) { drop(cbox.id); entry = null; }   // asked again after a reveal
    if (!entry) {
      entry = { box: cbox, s: stateFor(cbox, chart, frame, "ask", fresh(chart), firstWay(chart)), texts: {}, result: null, div: null, watcher: null, lifted: false };
      kept.set(cbox.id, entry);
    }
    Object.assign(entry.s, { box: cbox, chart: chart, frame: frame }); entry.box = cbox; entry.root = null;
    overlayFor(entry);              // a page not drawn yet: the panel now, the overlay from putBack
    if (state === "revealed") { finish(entry); }
    fill(entry, make("div", "hub-chart-panel", "", container), box);
    if (!entry.lifted && window.hubSheet && window.hubSheet.phone()) {
      entry.lifted = true;
      window.requestAnimationFrame(function () { lift(cbox); });
    }
  }
  function fill(entry, root, popBox) {             // the panel's content, again on a change of the way
    var s = entry.s, chart = s.chart, ways = WAYS[chart.kind] || [], surface, select, label;
    entry.root = root; entry.popBox = popBox; clear(root);
    freshSvg(entry);
    label = make("label", "hub-chart-way", "Answer By ", root);
    select = make("select", "", "", label);
    select.id = "hubChartAnswerBy";
    ways.forEach(function (w) { var o = make("option", "", w[1], select); o.value = w[0]; });
    select.value = s.way;
    select.addEventListener("change", function () {
      call(chart.kind, "clear", s);
      s.way = select.value;
      if (chart.kind === "pie") { while (s.answer.values[0].length && s.answer.values[0][s.answer.values[0].length - 1] === null) { s.answer.values[0].pop(); } }
      fill(entry, root, popBox);
    });
    s.panel = make("div", "hub-chart-surface", "", root);
    s.readout = make("p", "hub-chart-readout", "", root);
    surface = s.way === "typed" ? null : surfaceOf(chart.kind, s.way);
    if (surface) { call(chart.kind, "mount", s); } else { typedTable(entry, s.panel); }
    if (s.final) {
      if (surface) { call(chart.kind, "draw", s, true); }
      disable(root);
      result(entry, root);
      return;
    }
    button("Finished", "hub-chart-finished", root, function () { finished(popBox); }).id = "hubChartFinished";
  }
  function finished(box) { if (window.hubBoxes) { window.hubBoxes.reveal(box); } }   // the group revealed as a tap would
  function lift(box) {              // the phone: the box's element above the half sheet, by the part it covers, never more
    var element = host().elementsOf(box.id)[0], c = document.getElementById("viewerContainer"), dock, r, over;
    if (!element || !c) { return; }
    dock = parseFloat(window.getComputedStyle(document.documentElement).getPropertyValue("--hub-dock-bottom")) || 0;
    r = element.getBoundingClientRect(); over = r.bottom - (window.innerHeight - dock);
    if (over > 0) { c.scrollTop += Math.min(over, Math.max(0, r.top)); }
  }

  // --- typed values ------------------------------------------------------------------------------------
  function rowsOf(s) {              // [{name, j, i}]: a pie's sectors, bars by category x series, a line's chosen series
    var chart = s.chart, names = chart.categories || [], series = chart.series || [], rows = [];
    if (chart.kind === "pie") {
      for (var k = 0; k < Math.max(names.length, s.answer.values[0].length); k += 1) { rows.push({ name: names[k] || "Sector " + (k + 1), j: 0, i: k }); }
    } else if (chart.kind === "bars") {
      names.forEach(function (name, i) { series.forEach(function (one, j) { rows.push({ name: series.length > 1 ? name + " · " + one.name : name, j: j, i: i }); }); });
    } else {
      names.forEach(function (name, i) { rows.push({ name: name, j: s.answer.series, i: i }); });
    }
    return rows;
  }
  function prefill(s, j, i) {       // a value set by a tap shown as typed; with a base nothing (the base stays unshown)
    var v = (s.answer.values[j] || [])[i];
    if (!num(v) || baseOf(s.chart) !== null) { return ""; }
    return (s.chart.kind === "lines" && v < 0 ? "=" : "") + format(v);
  }
  function recompute(entry, j) {    // the series' values from the typed texts, in order (a line counts from the point before)
    var s = entry.s, chart = s.chart, sc = score(), base = baseOf(chart), values = s.answer.values, bad = {}, hide = false;
    var n = chart.kind === "pie" ? values[0].length : (chart.categories || []).length, previous = base, masked = entry.masked = entry.masked || {};
    Object.keys(entry.texts).forEach(function (key) { var at = key.split(":"); if (chart.kind === "pie" && Number(at[0]) === j) { n = Math.max(n, Number(at[1]) + 1); } });
    while (values[j].length < n) { values[j].push(null); }
    for (var i = 0; i < n; i += 1) {
      var text = entry.texts[j + ":" + i], v;
      if (text !== undefined) {
        v = String(text).trim() === "" ? null : chart.kind === "lines" ? sc.parse(text, previous)
          : chart.kind === "bars" && base !== null ? sc.ofBase(text, base) : sc.parse(text, null);
        if (v === null && String(text).trim() !== "") { bad[j + ":" + i] = true; }
        values[j][i] = v;
        if (String(text).trim() !== "") { hide = (chart.kind === "lines" && hide) || !/%\s*$/.test(String(text)); }
      } else if (num(values[j][i])) { hide = false; }   // a tap's point is the base's percent already
      masked[j + ":" + i] = base !== null && chart.kind !== "pie" && s.mode === "ask" && hide;   // a typed number gives the base away
      if (num(values[j][i])) { previous = values[j][i]; }
    }
    return bad;
  }
  function computed(chart, v) {
    if (chart.kind === "pie") { return num(v) ? format(v) + " %" : format(null); }
    return baseOf(chart) !== null ? ofBase(chart, v) : withUnit(chart, v);
  }
  function typedTable(entry, parent) {
    var s = entry.s, chart = s.chart, series = chart.series || [], cells = [], invalid = {}, table, body;
    if (chart.kind === "lines" && series.length > 1) {
      var label = make("label", "hub-chart-series-pick", "Series ", parent), pick = make("select", "", "", label);
      series.forEach(function (one, j) { var o = make("option", "", one.name || "Series " + (j + 1), pick); o.value = String(j); });
      pick.value = String(s.answer.series);
      pick.addEventListener("change", function () { s.answer.series = Number(pick.value); clear(parent); typedTable(entry, parent); });
    }
    table = make("table", "hub-chart-typed", "", parent); body = make("tbody", "", "", table);
    rowsOf(s).forEach(function (row) {
      var tr = make("tr", "", "", body), key = row.j + ":" + row.i, field;
      make("th", "", row.name, tr).setAttribute("scope", "row");
      field = make("input", "", "", make("td", "", "", tr));
      field.type = "text"; field.setAttribute("inputmode", "text"); field.setAttribute("aria-label", row.name);
      field.value = entry.texts[key] !== undefined ? entry.texts[key] : prefill(s, row.j, row.i);
      var cell = make("td", "", "", tr), read = make("span", "hub-chart-read", "", cell), out = make("span", "hub-chart-computed", "", cell);
      cells.push({ row: row, key: key, field: field, read: read, out: out });
      field.addEventListener("input", function () {
        entry.texts[key] = field.value;
        var bad = recompute(entry, row.j), was = !!invalid[key];
        Object.keys(invalid).forEach(function (k) { if (k.split(":")[0] === String(row.j)) { delete invalid[k]; } });
        Object.assign(invalid, bad); show();
        if (bad[key] && !was) { refuse(INVALID); }
        s.changed();
      });
    });
    function show() {
      cells.forEach(function (c) {
        var text = c.field.value, read = String(text).trim() === "" ? null : score().readAs(text);
        c.read.textContent = read || "";
        c.out.textContent = !s.final && entry.masked && entry.masked[c.key] ? format(null) : computed(chart, (s.answer.values[c.row.j] || [])[c.row.i]);
        if (invalid[c.key]) { c.field.setAttribute("aria-invalid", "true"); } else { c.field.removeAttribute("aria-invalid"); }
      });
    }
    show();
  }

  // --- the result --------------------------------------------------------------------------------------
  function cellsOf(tr, texts) { texts.forEach(function (text, k) { make(k ? "td" : "th", "", text, tr); }); return tr; }
  function shareText(chart, v) {    // a sector's share; with a base its value beside it
    var base = baseOf(chart);
    if (!num(v)) { return format(null); }
    return format(v) + " %" + (base === null ? "" : " · " + (chart.unit === "percent" ? format(base * v / 100) : withUnit(chart, base * v / 100)));
  }
  function result(entry, root) {
    var r = entry.result, sc = score(), chart = entry.s.chart, line, wrap, table, head, body;
    if (!r || r.empty) { make("p", "hub-chart-legend", NOTHING, root); return; }
    line = make("p", "hub-chart-result", sc.resultLine(r), root);
    line.setAttribute("data-hub-band", sc.band(r));
    make("p", "hub-chart-legend", LEGEND, root);
    wrap = make("div", "hub-chart-score-wrap", "", root);
    table = make("table", "hub-chart-score", "", wrap);
    head = make("tr", "", "", make("thead", "", "", table));
    ["Name", "Yours", "Key"].forEach(function (word) { make("th", "", word, head).setAttribute("scope", "col"); });
    body = make("tbody", "", "", table);
    (r.items || []).forEach(function (item) {
      if (chart.kind === "lines") { seriesRows(chart, item, body); return; }
      var text = chart.kind === "pie" ? shareText : withUnit;
      cellsOf(make("tr", "", "", body), [item.name || "", text(chart, item.yours), text(chart, item.key)]);
    });
  }
  function seriesRows(chart, item, body) {          // a line series: its directions and distance, a fold over its points
    var tr = make("tr", "", "", body), name = make("th", "", item.name || "", tr), rows = [];
    var said = make("td", "", (num(item.directions) ? item.directions + " of " + item.steps : format(null)) + (num(item.error) ? "; within " + format(item.error) + " %" : ""), tr);
    var fold = button("Points", "hub-chart-fold", name, function () {
      var open = fold.getAttribute("aria-expanded") !== "true";
      fold.setAttribute("aria-expanded", open ? "true" : "false");
      rows.forEach(function (row) { row.hidden = !open; });
    });
    said.colSpan = 2; name.setAttribute("scope", "row");
    fold.setAttribute("aria-expanded", "false");
    (item.points || []).forEach(function (point) {
      var row = cellsOf(make("tr", "hub-chart-point", "", body), [point.name || "", withUnit(chart, point.yours), withUnit(chart, point.key)]);
      row.hidden = true; rows.push(row);
    });
  }

  // --- the seam in the window "Chart" ------------------------------------------------------------------
  function mount(div, box, state, edit) {
    closeKey();
    if (state !== "edit" || !edit || !edit.data || !WAYS[edit.data.kind] || !div || !score()) { return; }
    var d = edit.data, label = make("label", "hub-chart-base", "Hidden Base ", div), field = make("input", "", "", label), holder;
    field.type = "text"; field.id = "hubChartBase"; field.setAttribute("inputmode", "decimal");
    field.value = num(d.base) ? format(d.base) : "";
    field.addEventListener("input", function () {
      var text = field.value.trim(), v = text === "" ? null : score().parse(text, null), was = field.hasAttribute("aria-invalid");
      if (text !== "" && v === null && !was) { refuse(INVALID); }
      if (text !== "" && !(v > 0)) { field.setAttribute("aria-invalid", "true"); return; }   // only a base above 0 is written
      field.removeAttribute("aria-invalid");
      edit.data.base = v; edit.changed();
    });
    if (rotation() !== 0) { make("p", "hub-chart-hint", UPRIGHT, div); return; }
    holder = make("div", "hub-chart-hand", "", div);
    button("Set by Hand", "", holder, function () { startKey(div, box, edit, holder); }).id = "hubChartHand";
  }
  function startShares(d) {         // a pie's key as shares (a percent pie as typed, cut at 100; another unit over its sum)
    var shares;
    try { shares = score().keyShares(d); } catch (error) { shares = []; }
    return (Array.isArray(shares) ? shares : []).map(function (v) { return num(v) ? v : null; });
  }
  function startKey(div, box, edit, holder) {
    var d = edit.data, frame = score().frame(d, aspectOf(box.page)), entry, root, s, answer;
    if (!frame) { refuse(UNMARKED); return; }
    closeKey();
    answer = { values: d.kind === "pie" ? [startShares(d)] : d.series.map(function (one) {
      return (d.categories || []).map(function (_n, i) { return num((one.values || [])[i]) ? one.values[i] : null; }); }), series: 0 };
    entry = { box: box, s: stateFor(box, d, frame, "key", answer, WAYS[d.kind][0][0]), texts: {}, div: null, seam: div, root: null, watcher: null };
    entry.start = JSON.parse(JSON.stringify(answer.values));   // what useKey writes back unchanged when it is left so
    if (!overlayFor(entry)) { return; }
    keyMode = entry; s = entry.s;
    entry.root = root = make("div", "hub-chart-panel", "", holder);
    freshSvg(entry);
    s.panel = make("div", "hub-chart-surface", "", root);
    s.readout = make("p", "hub-chart-readout", "", root);
    if (surfaceOf(d.kind, s.way)) { call(d.kind, "mount", s); } else { typedTable(entry, s.panel); }
    var actions = make("div", "hub-chart-key-actions", "", root);
    button("Use as the Key", "primary", actions, function () { useKey(entry, edit); }).id = "hubChartUseKey";
    button("Cancel", "", actions, closeKey).id = "hubChartKeyCancel";
    if (window.MutationObserver && div.parentNode) {   // the window's mount emptied or the window closed: the key mode ends
      entry.watcher = new MutationObserver(recheck); entry.watcher.observe(div.parentNode, { childList: true });
    }
  }
  function useKey(entry, edit) {    // the values into the working copy's series (a pie's names where it has fewer); never `unit`
    var d = edit.data, values = entry.s.answer.values, start = entry.start || [];   // a value left as it started stays as stored
    var same = function (j, i) { var v = (values[j] || [])[i]; return num(v) && v === (start[j] || [])[i]; };
    if (d.kind === "pie") {
      var shares = (values[0] || []).map(function (v) { return num(v) ? v : null; }), total = 0, factor = null;
      (d.series[0].values || []).forEach(function (v) { if (num(v)) { total += v; } });
      if (d.unit !== "percent") { factor = total > 0 ? total : num(d.base) && d.base > 0 ? d.base : null; }
      while (d.categories.length < shares.length) { d.categories.push("Sector " + (d.categories.length + 1)); }
      var old = (d.series[0].values || []).slice();
      d.series[0].values = d.categories.map(function (_n, i) { var v = shares[i]; return same(0, i) && i < old.length ? old[i] : num(v) ? tidy(factor === null ? v : v * factor / 100) : null; });
    } else {
      d.series.forEach(function (one, j) { var old = (one.values || []).slice(); one.values = d.categories.map(function (_n, i) { return same(j, i) ? old[i] : tidy((values[j] || [])[i]); }); });
    }
    edit.changed();
    closeKey();
  }
  function closeKey() {
    var entry = keyMode;
    if (!entry) { return; }
    keyMode = null;
    call(entry.s.chart.kind, "clear", entry.s);
    if (entry.watcher) { entry.watcher.disconnect(); }
    if (entry.div && entry.div.parentNode) { entry.div.parentNode.removeChild(entry.div); }
    if (entry.root && entry.root.parentNode) { entry.root.parentNode.removeChild(entry.root); }
  }

  // --- the page memory's readers and the registrations --------------------------------------------------------------
  function answerOf(boxId) {
    var entry = kept.get(Number(boxId));
    return entry ? { values: JSON.parse(JSON.stringify(entry.s.answer.values)), series: entry.s.answer.series, way: entry.s.way } : null;
  }
  function resultOf(boxId) { var entry = kept.get(Number(boxId)); return entry && entry.result ? JSON.parse(JSON.stringify(entry.result)) : null; }

  window.hubChartInput = Object.freeze({
    parse: window.hubChartScore ? window.hubChartScore.parse : function () { return null; },
    addSurface: addSurface, mount: mount, answerOf: answerOf, resultOf: resultOf
  });
  // The popover's tool, called fn(box, container, state); a host that passes the container first is read the same.
  function popoverTool(a, b, state) { if (a && a.nodeType === 1) { tool(b, a, state); } else { tool(a, b, state); } }
  if (window.hubBoxes) {
    window.hubBoxes.addPopoverTool(popoverTool, { place: "question" });
    window.hubBoxes.onChange(recheck);
    window.hubBoxes.onBoxDrawn(recheck);
  }
  if (window.hubPanes) { window.hubPanes.onPageRendered(putBack); }
}());
