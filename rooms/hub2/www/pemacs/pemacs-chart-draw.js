// rooms/hub2/www/pemacs/pemacs-chart-draw.js — the key of a chart box: pure geometry from the chart JSON and its svg.
// shapes(data, aspect) turns a chart (kind, frame, categories, series, unit, orientation, inner) into primitives in the
// aspect space A x 1 (A = page width / height; 4 decimals): sectors (clockwise from `start`; a percent pie's shares are
// value / 100, the rest left open; another unit's value / sum), four-point bars (group centres evenly from `first` to
// `last`, a group 0.8 of the spacing, series side by side, the value axis from `orientation`), polylines and dots.
// svg(primitives, viewBox, options) draws <svg class="hub-chart-key"> through createElementNS with presentation
// attributes only, preserveAspectRatio none; options: opacity, className, ground (a white rect, then options.outline).
// remap(data, from, to) maps every frame point between two bounds; boundsOf(box, aspect) the box's bounds in the space;
// describe(data) the chart's words ("Pie · 4 sectors · Percent").
// API window.hubChartDraw (frozen): KINDS, UNITS, CAPS, PALETTE, shapes, svg, remap, boundsOf, describe.
// Reads nothing; posts nothing; stores nothing. ES2017.

(function () {
  "use strict";

  var SVG = "http://www.w3.org/2000/svg";
  var KINDS = ["pie", "bars", "lines"];
  var UNITS = ["percent", "count", "currency", "other"];
  var CAPS = { series: 12, points: 120, sectors: 20, name: 60, unit: 20, chars: 20000 };
  // Blue, orange, green, red, purple, brown, pink, grey, olive, cyan, dark blue, gold.
  var PALETTE = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b",
    "#e377c2", "#7f7f7f", "#808000", "#17becf", "#1a2a6c", "#d4a017"];
  var FULL = 359.9999;                     // a sector of the whole circle: two arcs
  var DOT = 0.006;
  var UNIT_WORDS = { percent: "Percent", count: "Count", currency: "Currency", other: "Other" };

  function round4(v) { return Math.round(v * 10000) / 10000; }
  function colourOf(index) { return PALETTE[((Number(index) || 1) - 1) % PALETTE.length]; }
  function isNumber(v) { return typeof v === "number" && isFinite(v); }
  function isPoint(p) { return Array.isArray(p) && p.length === 2 && isNumber(p[0]) && isNumber(p[1]); }
  function at(point, aspect) { return [point[0] * aspect, point[1]]; }

  function valuesOf(series, count) {
    var values = series.values || [], out = [];
    for (var i = 0; i < count; i += 1) { out.push(isNumber(values[i]) ? values[i] : null); }
    return out;
  }

  // --- the primitives ----------------------------------------------------

  function pie(data, frame, aspect) {
    if (!isPoint(frame.centre) || !isPoint(frame.rim) || !isPoint(frame.start)) { return []; }
    var series = data.series[0], c = at(frame.centre, aspect), rim = at(frame.rim, aspect);
    var start = at(frame.start, aspect);
    var r = Math.sqrt((rim[0] - c[0]) * (rim[0] - c[0]) + (rim[1] - c[1]) * (rim[1] - c[1]));
    var theta = Math.atan2(start[1] - c[1], start[0] - c[0]) * (180 / Math.PI);
    var inner = Number(data.inner) || 0, n = data.categories.length;
    var values = valuesOf(series, n).map(function (v) { return v === null || v <= 0 ? null : v; });
    var shares;
    if (data.unit === "percent") {
      shares = values.map(function (v) { return v === null ? 0 : v / 100; });
    } else {
      var total = values.reduce(function (sum, v) { return v === null ? sum : sum + v; }, 0);
      if (total <= 0) { return []; }
      shares = values.map(function (v) { return v === null ? 0 : v / total; });
    }
    var out = [], before = 0, colour = Number(series.colour) || 1;
    for (var k = 0; k < shares.length; k += 1) {
      if (before >= 1) { break; }
      var share = shares[k];
      if (before + share > 1) { share = 1 - before; }
      if (share <= 0) { continue; }
      var a0 = theta + 360 * before;
      out.push({ type: "sector", cx: round4(c[0]), cy: round4(c[1]), r: round4(r),
        inner: round4(r * inner), a0: round4(a0), a1: round4(a0 + 360 * share),
        colour: (colour - 1 + k) % 12 + 1, index: k });
      before = before + share;
    }
    return out;
  }

  function bars(data, frame, aspect) {
    var known = frame.known && typeof frame.known === "object" ? frame.known : {};
    if (!isPoint(frame.origin) || !isPoint(frame.first) || !isPoint(frame.last) ||
        !isPoint(known.at) || !isNumber(known.value) || !known.value) { return []; }
    var o = at(frame.origin, aspect), u = data.orientation === "horizontal" ? [1, 0] : [0, -1];
    var v = [-u[1], u[0]], k = at(known.at, aspect);
    var along = (k[0] - o[0]) * u[0] + (k[1] - o[1]) * u[1];
    if (along === 0) { return []; }
    var scale = along / known.value, f = at(frame.first, aspect), l = at(frame.last, aspect);
    var tFirst = (f[0] - o[0]) * v[0] + (f[1] - o[1]) * v[1];
    var tLast = (l[0] - o[0]) * v[0] + (l[1] - o[1]) * v[1];
    var n = data.categories.length, m = data.series.length;
    var g = n > 1 ? 0.8 * Math.abs(tLast - tFirst) / (n - 1) : 0.05;
    var width = g / m, half = width / 2, out = [];
    var columns = data.series.map(function (s) { return valuesOf(s, n); });
    for (var i = 0; i < n; i += 1) {
      var centre = n > 1 ? tFirst + (tLast - tFirst) * i / (n - 1) : tFirst;
      for (var j = 0; j < m; j += 1) {
        var value = columns[j][i];
        if (value === null) { continue; }
        var t = centre + (j - (m - 1) / 2) * width, reach = value * scale;
        var points = [[t - half, 0], [t + half, 0], [t + half, reach], [t - half, reach]].map(function (p) {
          return [round4(o[0] + v[0] * p[0] + u[0] * p[1]), round4(o[1] + v[1] * p[0] + u[1] * p[1])];
        });
        out.push({ type: "bar", points: points, colour: Number(data.series[j].colour) || 1,
          series: j, index: i });
      }
    }
    return out;
  }

  function lines(data, frame, aspect) {
    var xs = frame.x, ys = frame.y;
    var refOk = function (ref) { return ref && typeof ref === "object" && isPoint(ref.at) && isNumber(ref.value); };
    if (!Array.isArray(xs) || xs.length !== 2 || !xs.every(isPoint) ||
        !Array.isArray(ys) || ys.length !== 2 || !ys.every(refOk)) { return []; }
    var v1 = ys[0].value, v2 = ys[1].value;
    if (v1 === v2) { return []; }
    var x0 = at(xs[0], aspect)[0], x1 = at(xs[1], aspect)[0];
    var y1 = at(ys[0].at, aspect)[1], y2 = at(ys[1].at, aspect)[1];
    var n = data.categories.length, out = [];
    data.series.forEach(function (series, j) {
      var colour = Number(series.colour) || 1, run = [], runs = [], dots = [];
      valuesOf(series, n).forEach(function (value, i) {
        if (value === null) { runs.push(run); run = []; return; }
        var x = n > 1 ? x0 + (x1 - x0) * i / (n - 1) : x0;
        var y = y1 + (value - v1) * (y2 - y1) / (v2 - v1);
        var point = [round4(x), round4(y)];
        run.push(point);
        dots.push({ type: "dot", x: point[0], y: point[1], colour: colour, series: j, index: i });
      });
      runs.push(run);
      runs.forEach(function (one) {
        if (one.length > 1) { out.push({ type: "polyline", points: one, colour: colour, series: j }); }
      });
      dots.forEach(function (dot) { out.push(dot); });
    });
    return out;
  }

  function shapes(data, aspect) {
    if (!data || typeof data !== "object" || !data.frame || typeof data.frame !== "object" ||
        !Array.isArray(data.series) || !data.series.length ||
        !Array.isArray(data.categories) || !data.categories.length || !Number(aspect)) { return []; }
    var draw = { pie: pie, bars: bars, lines: lines }[data.kind];
    return draw ? draw(data, data.frame, Number(aspect)) : [];
  }

  // --- the svg ---------------------------------------------------------

  function node(name, attributes) {
    var made = document.createElementNS(SVG, name);
    Object.keys(attributes).forEach(function (k) { made.setAttribute(k, attributes[k]); });
    return made;
  }

  function numbers(list) { return list.map(function (v) { return String(round4(v)); }).join(" "); }

  function sectorPath(s) {
    var point = function (angle, radius) {
      var rad = angle * (Math.PI / 180);
      return numbers([s.cx + radius * Math.cos(rad), s.cy + radius * Math.sin(rad)]);
    };
    var span = s.a1 - s.a0, large = span > 180 && span < FULL ? 1 : 0;
    var stops = span >= FULL ? [s.a0, s.a0 + span / 2, s.a1] : [s.a0, s.a1];
    var parts = ["M " + point(stops[0], s.r)], i;
    for (i = 1; i < stops.length; i += 1) { parts.push("A " + numbers([s.r, s.r]) + " 0 " + large + " 1 " + point(stops[i], s.r)); }
    if (s.inner > 0) {
      parts.push("L " + point(stops[stops.length - 1], s.inner));
      for (i = stops.length - 2; i >= 0; i -= 1) {
        parts.push("A " + numbers([s.inner, s.inner]) + " 0 " + large + " 0 " + point(stops[i], s.inner));
      }
    } else {
      parts.push("L " + numbers([s.cx, s.cy]));
    }
    return parts.join(" ") + " Z";
  }

  function pointsText(points) {
    return points.map(function (p) { return round4(p[0]) + "," + round4(p[1]); }).join(" ");
  }

  function element(shape) {
    var cls = " hub-chart-c" + shape.colour, fill = colourOf(shape.colour);
    if (shape.type === "sector") {
      return node("path", { "class": "hub-chart-sector" + cls, d: sectorPath(shape), fill: fill,
        "fill-opacity": "0.85", stroke: "#fff", "stroke-width": "0.002" });
    }
    if (shape.type === "bar") {
      return node("path", { "class": "hub-chart-bar" + cls, fill: fill, "fill-opacity": "0.85",
        d: "M " + shape.points.map(numbers).join(" L ") + " Z" });
    }
    if (shape.type === "polyline") {
      return node("polyline", { "class": "hub-chart-polyline" + cls, points: pointsText(shape.points),
        fill: "none", stroke: fill, "stroke-width": "2", "vector-effect": "non-scaling-stroke" });
    }
    return node("circle", { "class": "hub-chart-dot" + cls, cx: shape.x, cy: shape.y, r: DOT, fill: fill });
  }

  function outlineNode(outline) {
    var stroke = { fill: "none", stroke: "#888", "stroke-width": "0.004" };
    if (outline.type === "ellipse") {
      return node("ellipse", Object.assign({ cx: outline.cx, cy: outline.cy, rx: outline.rx, ry: outline.ry }, stroke));
    }
    return node("path", Object.assign({ d: "M " + (outline.points || []).map(numbers).join(" L ") + " Z" }, stroke));
  }

  function svg(primitives, viewBox, options) {
    options = options || {};
    var root = node("svg", { "class": "hub-chart-key" + (options.className ? " " + options.className : ""),
      viewBox: numbers([viewBox.l, viewBox.t, viewBox.w, viewBox.h]),
      preserveAspectRatio: "none", width: "100%", height: "100%" });
    if (typeof options.opacity === "number") { root.setAttribute("opacity", String(options.opacity)); }
    if (options.ground) {
      root.appendChild(node("rect", { "class": "hub-chart-ground", x: viewBox.l, y: viewBox.t,
        width: viewBox.w, height: viewBox.h, fill: "#fff" }));
      if (options.outline) { root.appendChild(outlineNode(options.outline)); }
    }
    (primitives || []).forEach(function (shape) { root.appendChild(element(shape)); });
    return root;
  }

  // --- remap, boundsOf, describe ---------------------------------------------

  function mapped(value, from, to) {
    if (isPoint(value)) {
      return [round4(to.l + (value[0] - from.l) * to.w / from.w),
        round4(to.t + (value[1] - from.t) * to.h / from.h)];
    }
    if (Array.isArray(value)) { return value.map(function (item) { return mapped(item, from, to); }); }
    if (value && typeof value === "object") {
      var out = {};
      Object.keys(value).forEach(function (k) { out[k] = k === "value" ? value[k] : mapped(value[k], from, to); });
      return out;
    }
    return value;
  }

  function remap(data, from, to) {
    var out = JSON.parse(JSON.stringify(data));
    if (!from || !from.w || !from.h || !out || typeof out.frame !== "object" || !out.frame) { return out; }
    out.frame = mapped(out.frame, from, to);
    return out;
  }

  function boundsOf(box, aspect) {
    var geometry = (box && box.geometry) || {}, l, t, w, h;
    if (Array.isArray(geometry.points)) {
      var xs = geometry.points.map(function (p) { return p[0]; });
      var ys = geometry.points.map(function (p) { return p[1]; });
      l = Math.min.apply(null, xs); t = Math.min.apply(null, ys);
      w = Math.max.apply(null, xs) - l; h = Math.max.apply(null, ys) - t;
    } else {
      l = Number(geometry.l) || 0; t = Number(geometry.t) || 0;
      w = Number(geometry.w) || 0; h = Number(geometry.h) || 0;
    }
    var a = Number(aspect) || 1;
    return { l: round4(l * a), t: round4(t), w: round4(w * a), h: round4(h) };
  }

  function count(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function describe(data) {
    if (!data || typeof data !== "object" || KINDS.indexOf(data.kind) < 0) { return "No chart"; }
    var unit = UNIT_WORDS[data.unit] || UNIT_WORDS.count;
    if (data.unit === "other" && data.unit_text) { unit += " (" + data.unit_text + ")"; }
    var n = (data.categories || []).length, m = (data.series || []).length;
    if (data.kind === "pie") { return ["Pie", count(n, "sector", "sectors"), unit].join(" · "); }
    var head = data.kind === "bars" ? "Bars" : "Lines";
    var points = data.kind === "bars" ? count(n, "category", "categories") : count(n, "point", "points");
    return [head, count(m, "series", "series"), points, unit].join(" · ");
  }

  window.hubChartDraw = Object.freeze({
    KINDS: KINDS, UNITS: UNITS, CAPS: CAPS, PALETTE: PALETTE,
    shapes: shapes, svg: svg, remap: remap, boundsOf: boundsOf, describe: describe
  });
})();
