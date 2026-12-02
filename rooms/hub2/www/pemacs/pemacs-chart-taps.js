// rooms/hub2/www/pemacs/pemacs-chart-taps.js — the answer surfaces "pie" and "bars" of a chart box.
// Title Case button labels.
// Registers two surfaces with hubChartInput.addSurface at load (nothing without it); no global of its own. A surface
// gets the input script's state `s` ({box, chart, frame, aspect, svg, panel, answer, way, mode, coarse, primitives,
// toLocal, changed, say, refuse}); the input script draws the answer on every s.changed().
// Pie (way "taps"): a tap (pointerup within 10 px of its pointerdown) inside the circle adds a sector (at most
// SECTORS_MAX); one row per sector with a 0-100 range; Add a Sector, Remove the Last Sector; the readout "Left: 12 %".
// Bars (ways "drag", "ranks"): hubChartScore.slotAt names the bar under the pointer; a fine pointer's press sets it and
// its moves follow (pointer captured); a coarse pointer sets it at the tap; one row per bar with a range; with a hidden
// base the range runs in percents of it. draw(s, final) repaints the rows; clear(s) removes listeners and rows.
// Pointer listeners on s.svg only; posts nothing; stores nothing; no key listener. createElement and textContent; ES2017.

(function () {
  "use strict";

  var TAP_PX = 10;                                    // the study tap: a tap moves at most 10 px
  var states = new WeakMap();                         // s -> the surface's own state

  function score() { return window.hubChartScore; }
  function isNumber(v) { return typeof v === "number" && isFinite(v); }
  function away(v, step) {                            // half away from zero, to a multiple of step
    var n = Math.round(Math.abs(v) / step) * step;
    return v < 0 ? -n : n;
  }
  function fmt(v) { return score().format(v); }
  function make(tag, className, text, parent) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text) { node.textContent = text; }
    if (parent) { parent.appendChild(node); }
    return node;
  }
  function button(text, parent, onClick) {
    var b = make("button", "", text, parent);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }
  function local(s, event) {                          // the event's point in the viewBox's units
    var p = s.toLocal(event);
    if (Array.isArray(p)) { return { x: p[0], y: p[1] }; }
    return p && isNumber(p.x) && isNumber(p.y) ? p : null;
  }
  // A second finger (not primary) or another mouse button is no tap and spoils the one under way.
  function primary(event) { return event.isPrimary !== false && !(event.pointerType === "mouse" && event.button !== 0); }
  function moved(press, event) { return Math.hypot(event.clientX - press.cx, event.clientY - press.cy) > TAP_PX; }
  function overlay(s) { return s.svg && s.svg.parentNode && s.svg.parentNode.setAttribute ? s.svg.parentNode : null; }
  function listen(s, st, handlers) {
    Object.keys(handlers).forEach(function (type) {
      var fn = function (event) { if (!st.final) { handlers[type](event); } };
      s.svg.addEventListener(type, fn);
      st.off.push(function () { s.svg.removeEventListener(type, fn); });
    });
  }
  function ranged(range, min, max, step) {
    range.type = "range";
    range.min = String(min);
    range.max = String(max);
    range.step = String(step);
  }

  // --- the pie ----------------------------------------------------------------------------------------------

  function shares(s) {
    if (!Array.isArray(s.answer.values)) { s.answer.values = []; }
    if (!Array.isArray(s.answer.values[0])) { s.answer.values[0] = []; }
    return s.answer.values[0];
  }
  function touchedOf(s, row) {
    var t = Array.isArray(s.answer.touched) ? s.answer.touched : [];
    while (t.length < row.length) { t.push(isNumber(row[t.length])); }    // a typed or a key's share counts as set
    t.length = row.length;
    s.answer.touched = t;
    return t;
  }
  function settle(s) {
    var row = shares(s), out = score().equalShares(row.slice(), touchedOf(s, row).slice());
    if (Array.isArray(out)) { out.forEach(function (v, k) { row[k] = v; }); }
  }
  function sectorName(s, i) {
    var names = s.chart.categories || [];
    return typeof names[i] === "string" && names[i] ? names[i] : "Sector " + (i + 1);
  }
  function sectorRow(s, st, i) {
    var root = make("div", "hub-chart-answer-row", "", st.list);
    make("span", "", sectorName(s, i), root);
    var range = make("input", "", "", root);
    ranged(range, 0, 100, 1);
    range.setAttribute("aria-label", sectorName(s, i));
    var out = make("span", "", "", root);
    range.addEventListener("input", function () {
      var row = shares(s), value = Number(range.value);
      if (st.final || !isNumber(value) || i >= row.length) { return; }
      row[i] = value;
      touchedOf(s, row)[i] = true;
      settle(s);
      paintPie(s, st);
      s.changed();
    });
    return { root: root, range: range, out: out };
  }
  function paintPie(s, st) {
    var row = shares(s), max = score().SECTORS_MAX, sum = 0;
    while (st.rows.length > row.length) { st.rows.pop().root.remove(); }
    while (st.rows.length < row.length) { st.rows.push(sectorRow(s, st, st.rows.length)); }
    st.rows.forEach(function (r, i) {
      var v = isNumber(row[i]) ? row[i] : 0;
      sum += v;
      r.range.value = String(Math.round(v));
      r.out.textContent = fmt(v) + " %";
      r.range.setAttribute("aria-valuetext", r.out.textContent);
      r.range.disabled = st.final;
    });
    st.add.disabled = st.final || row.length >= max;
    st.cut.disabled = st.final || !row.length;
    var left = away(100 - sum, 0.01);
    s.say(left < 0 ? "Over by " + fmt(-left) + " %" : "Left: " + fmt(left) + " %");
  }
  function addSector(s, st) {
    var row = shares(s);
    if (row.length >= score().SECTORS_MAX) { s.refuse("A pie takes at most 20 sectors."); return; }
    row.push(null);
    touchedOf(s, row)[row.length - 1] = false;
    settle(s);
    paintPie(s, st);
    s.changed();
  }
  function removeSector(s, st) {
    var row = shares(s);
    if (!row.length) { return; }
    row.pop();
    touchedOf(s, row);
    settle(s);
    paintPie(s, st);
    s.changed();
  }
  function pieTap(s, st, event) {
    var p = local(s, event), turn = p ? s.frame.turnAt(p.x, p.y) : null;
    if (turn === null || turn === undefined) { s.refuse("Tap inside the chart."); return; }
    addSector(s, st);
  }
  function mountPie(s) {
    var st = { final: false, press: null, rows: [], off: [] };
    var row = shares(s);
    while (row.length && !isNumber(row[row.length - 1])) { row.pop(); }   // a trailing gap is no sector yet
    touchedOf(s, row);
    st.root = make("div", "", "", s.panel);
    st.list = make("div", "", "", st.root);
    var buttons = make("div", "", "", st.root);
    st.add = button("Add a Sector", buttons, function () { if (!st.final) { addSector(s, st); } });
    st.cut = button("Remove the Last Sector", buttons, function () { if (!st.final) { removeSector(s, st); } });
    states.set(s, st);
    listen(s, st, {
      pointerdown: function (event) { st.press = primary(event) ? { id: event.pointerId, cx: event.clientX, cy: event.clientY } : null; },
      pointercancel: function () { st.press = null; },
      pointerup: function (event) {
        var press = st.press;
        st.press = null;
        if (press && press.id === event.pointerId && !moved(press, event)) { pieTap(s, st, event); }
      }
    });
    paintPie(s, st);
  }

  // --- the bars ---------------------------------------------------------------------------------------

  function baseOf(chart) { return isNumber(chart.base) && chart.base !== 0 ? chart.base : null; }
  function digitsOf(step) { return Math.max(0, -Math.round(Math.log10(step))); }
  function rangeOf(s, base) {
    var signed = !!s.chart.signed, most = score().BASE_MAX;
    if (base !== null) { return { lo: signed ? -most : 0, hi: most, step: 1, digits: 0 }; }
    var b = window.hubChartDraw.boundsOf(s.box, s.aspect);
    var corners = [[b.l, b.t], [b.l + b.w, b.t], [b.l, b.t + b.h], [b.l + b.w, b.t + b.h]];
    var values = corners.map(function (c) { return s.frame.valueAt(c[0], c[1]); }).filter(isNumber);
    var top = values.length ? Math.max.apply(null, values) : 0;
    var bottom = values.length ? Math.min.apply(null, values) : 0;
    var lo = signed ? Math.min(0, bottom) : 0, hi = top > lo ? top : lo + 1;
    var step = Math.pow(10, Math.round(Math.log10((hi - lo) / 100))), digits = digitsOf(step);
    return { lo: Number((Math.floor(lo / step) * step).toFixed(digits)),
      hi: Number((Math.ceil(hi / step) * step).toFixed(digits)), step: step, digits: digits };
  }
  function toSlider(st, v) { return st.base === null ? v : v / st.base * 100; }
  function fromSlider(st, x) { return st.base === null ? x : st.base * x / 100; }
  function snap(st, x) {
    var r = st.range, v = Number(away(x, r.step).toFixed(r.digits));
    return Math.min(r.hi, Math.max(r.lo, v));
  }
  function barName(s, st, i, j) {
    var names = s.chart.categories || [], series = s.chart.series || [];
    var name = typeof names[i] === "string" && names[i] ? names[i] : "Bar " + (i + 1);
    if (st.m < 2) { return name; }
    return name + ", " + ((series[j] && series[j].name) || "Series " + (j + 1));
  }
  function shown(s, st, v) {
    if (st.base !== null) { return fmt(toSlider(st, v)) + " % of the base"; }
    var word = score().unitWord(s.chart);
    return fmt(v) + (word ? " " + word : "");
  }
  function columns(s, st) {
    if (!Array.isArray(s.answer.values)) { s.answer.values = []; }
    for (var j = 0; j < st.m; j += 1) {
      var list = Array.isArray(s.answer.values[j]) ? s.answer.values[j] : [];
      while (list.length < st.n) { list.push(null); }
      s.answer.values[j] = list;
    }
    return s.answer.values;
  }
  function paintBar(s, st, r) {
    var v = columns(s, st)[r.j][r.i];
    if (isNumber(v)) {
      r.range.removeAttribute("data-hub-unset");
      r.range.value = String(snap(st, toSlider(st, v)));
      r.out.textContent = shown(s, st, v);
    } else {
      r.range.setAttribute("data-hub-unset", "");
      r.range.value = "0";                            // the axis: an unset bar never looks set at half height
      r.out.textContent = "—";
    }
    r.range.setAttribute("aria-valuetext", r.out.textContent);
    r.range.disabled = st.final;
  }
  function setBar(s, st, i, j, x) {
    var v = fromSlider(st, snap(st, x));
    if (!isNumber(v)) { return; }
    columns(s, st)[j][i] = v;
    st.rows.forEach(function (r) { if (r.i === i && r.j === j) { paintBar(s, st, r); } });
    s.say(barName(s, st, i, j) + ": " + shown(s, st, v));
    s.changed();
  }
  function barRow(s, st, i, j) {
    var root = make("div", "hub-chart-answer-row", "", st.list), series = s.chart.series || [];
    make("span", "", (s.chart.categories || [])[i] || "Bar " + (i + 1), root);
    if (st.m > 1) { make("span", "", (series[j] && series[j].name) || "Series " + (j + 1), root); }
    var range = make("input", "", "", root);
    ranged(range, st.range.lo, st.range.hi, st.range.step);
    range.setAttribute("aria-label", barName(s, st, i, j));
    var r = { i: i, j: j, root: root, range: range, out: make("span", "", "", root) };
    range.addEventListener("input", function () {
      var x = Number(range.value);
      if (st.final || !isNumber(x)) { return; }
      range.removeAttribute("data-hub-unset");
      setBar(s, st, i, j, x);
    });
    return r;
  }
  function chips(s, st) {
    var row = make("div", "hub-chart-chips", "", st.root);
    st.chips = (s.chart.series || []).map(function (series, j) {
      var chip = make("button", "hub-chart-chip", "", row);
      chip.type = "button";
      make("span", "hub-chart-swatch hub-chart-c" + (Number(series.colour) || 1), "", chip);
      chip.appendChild(document.createTextNode(series.name || "Series " + (j + 1)));
      chip.addEventListener("click", function () {
        if (st.final) { return; }
        st.chosen = j;
        st.chips.forEach(function (c, k) { c.setAttribute("aria-pressed", k === j ? "true" : "false"); });
      });
      chip.setAttribute("aria-pressed", j === st.chosen ? "true" : "false");
      return chip;
    });
  }
  function probeOf(s) {                               // every bar at the known value, so slotAt finds every place
    var copy = JSON.parse(JSON.stringify(s.chart)), known = ((copy.frame || {}).known || {}).value;
    var v = isNumber(known) && known ? known : 1;
    (copy.series || []).forEach(function (series) { series.values = (copy.categories || []).map(function () { return v; }); });
    return copy;
  }
  function slotOf(s, st, p) {
    var hit = p ? score().slotAt(p.x, p.y, s.primitives(probeOf(s))) : null;
    if (!hit || !isNumber(hit.category) || hit.category >= st.n) { return null; }
    return { i: hit.category, j: st.m > 1 ? st.chosen : (isNumber(hit.series) ? hit.series : 0) };
  }
  function setAt(s, st, slot, p) {
    var value = s.frame.valueAt(p.x, p.y);
    if (isNumber(value)) { setBar(s, st, slot.i, slot.j, toSlider(st, value)); }
  }
  function endDrag(s, st) {
    if (!st.drag) { return; }
    var id = st.drag.id, div = overlay(s);
    st.drag = null;
    if (div) { div.removeAttribute("data-hub-dragging"); }
    try {
      s.svg.releasePointerCapture(id);
    } catch (error) {
      return;                                         // the capture has ended already
    }
  }
  function barsDown(s, st, event) {
    if (!primary(event)) { st.press = null; return; }
    if (st.drag) { return; }
    if (s.coarse || event.pointerType === "touch") {  // a coarse press only notes its point
      st.press = { id: event.pointerId, cx: event.clientX, cy: event.clientY, p: local(s, event) };
      return;
    }
    var p = local(s, event), slot = slotOf(s, st, p);
    if (!slot) { return; }
    event.preventDefault();
    try {
      s.svg.setPointerCapture(event.pointerId);
    } catch (error) {
      return;                                         // a pointer that has ended already
    }
    st.drag = { id: event.pointerId, slot: slot };
    if (overlay(s)) { overlay(s).setAttribute("data-hub-dragging", ""); }
    setAt(s, st, slot, p);
  }
  function barsUp(s, st, event) {
    if (st.drag) {
      if (st.drag.id === event.pointerId) { endDrag(s, st); }
      return;
    }
    var press = st.press;
    st.press = null;
    if (!(s.coarse || event.pointerType === "touch") || !press || press.id !== event.pointerId) { return; }
    if (moved(press, event)) { return; }              // a swipe scrolls the page and sets nothing
    var slot = slotOf(s, st, press.p);
    if (slot) { setAt(s, st, slot, press.p); }
  }
  function mountBars(s) {
    var st = { final: false, press: null, drag: null, rows: [], chips: [], off: [], chosen: 0 };
    st.n = (s.chart.categories || []).length;
    st.m = (s.chart.series || []).length;
    st.base = baseOf(s.chart);
    st.range = rangeOf(s, st.base);
    columns(s, st);
    st.root = make("div", "", "", s.panel);
    if (st.m > 1) { chips(s, st); }
    st.list = make("div", "", "", st.root);
    for (var i = 0; i < st.n; i += 1) {
      for (var j = 0; j < st.m; j += 1) { st.rows.push(barRow(s, st, i, j)); }
    }
    states.set(s, st);
    listen(s, st, {
      pointerdown: function (event) { barsDown(s, st, event); },
      pointermove: function (event) {
        if (!st.drag || st.drag.id !== event.pointerId) { return; }
        event.preventDefault();
        var p = local(s, event);
        if (p) { setAt(s, st, st.drag.slot, p); }
      },
      pointerup: function (event) { barsUp(s, st, event); },
      pointercancel: function () { st.press = null; endDrag(s, st); }
    });
    st.rows.forEach(function (r) { paintBar(s, st, r); });
  }

  // --- both --------------------------------------------------------------------------------------------------------

  function draw(s, final) {
    var st = states.get(s);
    if (!st) { return; }
    st.final = !!final;
    if (st.final) { st.press = null; endDrag(s, st); }
    if (st.add) { paintPie(s, st); return; }
    st.rows.forEach(function (r) { paintBar(s, st, r); });
    st.chips.forEach(function (c) { c.disabled = st.final; });
  }
  function clear(s) {
    var st = states.get(s);
    if (!st) { return; }
    endDrag(s, st);
    st.off.forEach(function (off) { off(); });
    if (st.root && st.root.parentNode) { st.root.parentNode.removeChild(st.root); }
    states.delete(s);
  }

  var input = window.hubChartInput;
  if (!input || typeof input.addSurface !== "function") { return; }
  input.addSurface("pie", { ways: ["taps"], mount: mountPie, draw: draw, clear: clear });
  input.addSurface("bars", { ways: ["drag", "ranks"], mount: mountBars, draw: draw, clear: clear });
})();
