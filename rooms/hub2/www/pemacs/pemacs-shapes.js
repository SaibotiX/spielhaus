// rooms/hub2/www/pemacs/pemacs-shapes.js — the geometry and element helpers the boxes share.
// No fetch: the boxes are saved through pemacsStore by the host.
// API: window.hubShapes (frozen)
//   constants SHAPES, COLOURS (8), MIN_SIDE (0.005), CLOSE_PX, CLOSE_PX_TOUCH, MAX_POINTS (100), DECIMALS (4)
//   round4; toUnrotated, toRotated (the viewer's data-main-rotation rules); pointer(layer, x, y, rotation) -> [x, y] fractions
//   normalize(shape, geometry) -> geometry | null (corners clamped, 4 decimals, sides >= MIN_SIDE; a polygon 3..100 points spread >= MIN_SIDE)
//   bounds, groupBounds, contains(box, x, y, margin), rectOf, shifted, resized, regionDefault(boxes, marginPercent, w, h)
//   colours(boxes) -> {page: {number: 1..8}}: a group keeps its colour from an earlier page unless taken on this one
//   element(box, colour, groupSize) -> div.hub-box (spans for hint and question, a dot for a group), place(node, box)
//   fits(box, pageWidth, pageHeight) -> whether the question fits on the mask at scale 1
//   handles(node, box), clearHandles(node); reason(status, body) -> a refusal's sentence
// Reads nothing of the viewer. createElement and textContent only; style-property percent writes. ES2017.

(function () {
  "use strict";

  var SHAPES = ["rect", "ellipse", "polygon"];
  var COLOURS = 8;
  var MIN_SIDE = 0.005;
  var CLOSE_PX = 12;
  var CLOSE_PX_TOUCH = 22;
  var MAX_POINTS = 100;
  var DECIMALS = 4;
  var SVG = "http://www.w3.org/2000/svg";
  var SIDES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
  // Where each side handle sits, in percent of the box.
  var SIDE_AT = { nw: [0, 0], n: [50, 0], ne: [100, 0], e: [100, 50],
    se: [100, 100], s: [50, 100], sw: [0, 100], w: [0, 50] };
  var MEASURE_FONT_PX = 12;
  var HINT_LINES = 2;

  function round4(x) {
    var factor = Math.pow(10, DECIMALS);
    return Math.round(Number(x) * factor) / factor;
  }

  function clamp(x) {
    var n = Number(x);
    if (!(n === n)) { return 0; }                         // NaN
    return n < 0 ? 0 : n > 1 ? 1 : n;
  }

  function finite(x) {
    return typeof x === "number" && isFinite(x);
  }

  // --- rotation -----------------------------------------------------------
  // The viewer rotates a page's layers with its own rules on
  // [data-main-rotation]: 90 is `rotate(90deg) translateY(-100%)`, 180 is
  // `rotate(180deg) translate(-100%, -100%)`, 270 is
  // `rotate(270deg) translateX(-100%)` (transform-origin 0 0). A point
  // (u, v) of the rotated box on screen is this point of the unrotated page.
  function toUnrotated(u, v, rotation) {
    switch (((Number(rotation) || 0) % 360 + 360) % 360) {
      case 90:
        return [v, 1 - u];
      case 180:
        return [1 - u, 1 - v];
      case 270:
        return [1 - v, u];
      default:
        return [u, v];
    }
  }

  function toRotated(x, y, rotation) {
    switch (((Number(rotation) || 0) % 360 + 360) % 360) {
      case 90:
        return [1 - y, x];
      case 180:
        return [1 - x, 1 - y];
      case 270:
        return [y, 1 - x];
      default:
        return [x, y];
    }
  }

  function pointer(layer, clientX, clientY, rotation) {
    var rect = layer.getBoundingClientRect();
    var u = rect.width > 0 ? clamp((clientX - rect.left) / rect.width) : 0;
    var v = rect.height > 0 ? clamp((clientY - rect.top) / rect.height) : 0;
    return toUnrotated(u, v, rotation);
  }

  // --- geometry -----------------------------------------------------------

  // The server's rules twinned (check_geometry in app/pemacs/state.py): a
  // rect or ellipse by its corners clamped to the page, at least MIN_SIDE
  // wide and high; a polygon of 3 to MAX_POINTS points, each clamped,
  // repeats dropped, spread at least MIN_SIDE wide and high (a tiny one is
  // null, as a tiny rect is).
  function normalize(shape, geometry) {
    if (!geometry || typeof geometry !== "object") { return null; }
    if (shape === "polygon") {
      var raw = Array.isArray(geometry.points) ? geometry.points : [];
      var points = [];
      raw.forEach(function (point) {
        if (!Array.isArray(point) || !finite(point[0]) || !finite(point[1])) {
          return;
        }
        var x = round4(clamp(point[0]));
        var y = round4(clamp(point[1]));
        var last = points[points.length - 1];
        if (!last || last[0] !== x || last[1] !== y) { points.push([x, y]); }
      });
      var first = points[0];
      var end = points[points.length - 1];
      if (points.length > 1 && first[0] === end[0] && first[1] === end[1]) {
        points.pop();
      }
      if (points.length < 3 || points.length > MAX_POINTS) { return null; }
      var xs = points.map(function (p) { return p[0]; });
      var ys = points.map(function (p) { return p[1]; });
      // app/pemacs/state.py _polygon: the points' spread at least MIN_SIDE both ways
      if (Math.max.apply(null, xs) - Math.min.apply(null, xs) + 1e-9 < MIN_SIDE
          || Math.max.apply(null, ys) - Math.min.apply(null, ys) + 1e-9 < MIN_SIDE) {
        return null;
      }
      return { points: points };
    }
    if (shape !== "rect" && shape !== "ellipse") { return null; }
    if (![geometry.l, geometry.t, geometry.w, geometry.h].every(finite)) {
      return null;
    }
    var l = round4(clamp(geometry.l));
    var t = round4(clamp(geometry.t));
    var r = round4(clamp(geometry.l + geometry.w));
    var b = round4(clamp(geometry.t + geometry.h));
    var w = round4(r - l);
    var h = round4(b - t);
    if (w < MIN_SIDE || h < MIN_SIDE) { return null; }
    return { l: l, t: t, w: w, h: h };
  }

  function bounds(geometry) {
    if (geometry && Array.isArray(geometry.points)) {
      var xs = geometry.points.map(function (p) { return p[0]; });
      var ys = geometry.points.map(function (p) { return p[1]; });
      var l = Math.min.apply(null, xs);
      var t = Math.min.apply(null, ys);
      return { l: l, t: t, w: Math.max.apply(null, xs) - l,
        h: Math.max.apply(null, ys) - t };
    }
    return { l: geometry.l, t: geometry.t, w: geometry.w, h: geometry.h };
  }

  function groupBounds(boxes) {
    var all = null;
    (boxes || []).forEach(function (box) {
      var b = bounds(box.geometry);
      if (!all) {
        all = { l: b.l, t: b.t, r: b.l + b.w, b: b.t + b.h };
        return;
      }
      all.l = Math.min(all.l, b.l);
      all.t = Math.min(all.t, b.t);
      all.r = Math.max(all.r, b.l + b.w);
      all.b = Math.max(all.b, b.t + b.h);
    });
    return all ? { l: all.l, t: all.t, w: all.r - all.l, h: all.b - all.t }
      : null;
  }

  // Even-odd: the ray from (x, y) to the right crosses an odd number of
  // edges.
  function insidePolygon(points, x, y) {
    var inside = false;
    for (var i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
      var xi = points[i][0], yi = points[i][1];
      var xj = points[j][0], yj = points[j][1];
      if ((yi > y) !== (yj > y)
          && x < (xj - xi) * (y - yi) / (yj - yi) + xi) {
        inside = !inside;
      }
    }
    return inside;
  }

  function contains(box, x, y, margin) {
    var m = Number(margin) || 0;
    var g = box.geometry;
    var b = bounds(g);
    var inBounds = x >= b.l - m && x <= b.l + b.w + m
      && y >= b.t - m && y <= b.t + b.h + m;
    if (box.shape === "ellipse") {
      var rx = b.w / 2 + m, ry = b.h / 2 + m;
      var dx = x - (b.l + b.w / 2), dy = y - (b.t + b.h / 2);
      return rx > 0 && ry > 0
        && (dx * dx) / (rx * rx) + (dy * dy) / (ry * ry) <= 1;
    }
    if (box.shape === "polygon") {
      if (insidePolygon(g.points, x, y)) { return true; }
      // A small shape is taken by its grown bounds, so a finger finds it.
      return m > 0 && (b.w < 2 * m || b.h < 2 * m) && inBounds;
    }
    return inBounds;
  }

  function rectOf(a, b) {
    return { l: Math.min(a[0], b[0]), t: Math.min(a[1], b[1]),
      w: Math.abs(b[0] - a[0]), h: Math.abs(b[1] - a[1]) };
  }

  // The geometry shifted by (dx, dy).
  function shifted(g, dx, dy) {
    return g.points ? { points: g.points.map(function (p) {
      return [p[0] + dx, p[1] + dy];
    }) } : { l: g.l + dx, t: g.t + dy, w: g.w, h: g.h };
  }

  // The geometry with one handle (a side, a corner or a point) moved; a
  // rect or ellipse never under MIN_SIDE.
  function resized(g, name, dx, dy) {
    if (g.points) {
      return { points: g.points.map(function (p, i) {
        return i === Number(name.slice(1)) ? [p[0] + dx, p[1] + dy] : p;
      }) };
    }
    var l = g.l, t = g.t, r = g.l + g.w, b = g.t + g.h, m = MIN_SIDE;
    if (name.indexOf("w") >= 0) { l = Math.min(l + dx, r - m); }
    if (name.indexOf("e") >= 0) { r = Math.max(r + dx, l + m); }
    if (name.indexOf("n") >= 0) { t = Math.min(t + dy, b - m); }
    if (name.indexOf("s") >= 0) { b = Math.max(b + dy, t + m); }
    return { l: l, t: t, w: r - l, h: b - t };
  }

  function regionDefault(boxes, marginPercent, pageWidth, pageHeight) {
    var group = groupBounds(boxes);
    if (!group) { return null; }
    var m = (Number(marginPercent) || 0) / 100;
    var ratio = pageHeight > 0 ? pageWidth / pageHeight : 1;
    var my = m * ratio;
    var l = clamp(group.l - m), t = clamp(group.t - my);
    var r = clamp(group.l + group.w + m), b = clamp(group.t + group.h + my);
    return { l: round4(l), t: round4(t), w: round4(r - l), h: round4(b - t) };
  }

  // --- colours ---------------------------------------------------------
  // Pages ascending, on each page the groups by number; a group keeps its
  // colour from an earlier page unless a group before it on this page holds
  // it; a new group takes the lowest colour free on the page, and beyond
  // eight the least used one. A box without a page is page 0.
  function colours(boxes) {
    var byPage = {};
    (boxes || []).forEach(function (box) {
      var page = finite(box.page) ? box.page : 0;
      byPage[page] = byPage[page] || {};
      byPage[page][box.number] = true;
    });
    var pages = Object.keys(byPage).map(Number).sort(function (a, b) {
      return a - b;
    });
    var kept = {};
    var result = {};
    pages.forEach(function (page) {
      var used = {};
      var numbers = Object.keys(byPage[page]).map(Number).sort(
        function (a, b) { return a - b; });
      result[page] = {};
      numbers.forEach(function (number) {
        var index = kept[number];
        if (!(index > 0) || used[index]) {
          index = 0;
          var fewest = Infinity;
          for (var i = 1; i <= COLOURS; i += 1) {
            var count = used[i] || 0;
            if (count < fewest) { fewest = count; index = i; }
          }
        }
        kept[number] = index;
        used[index] = (used[index] || 0) + 1;
        result[page][number] = index;
      });
    });
    return result;
  }

  // --- elements -----------------------------------------------------------

  function percent(fraction) {
    return round4(fraction * 100) + "%";
  }

  function span(cls, text) {
    var node = document.createElement("span");
    node.className = cls;
    node.textContent = text || "";
    return node;
  }

  function polygonPoints(geometry) {
    var b = bounds(geometry);
    return geometry.points.map(function (p) {
      return round4(b.w > 0 ? (p[0] - b.l) / b.w : 0) + ","
        + round4(b.h > 0 ? (p[1] - b.t) / b.h : 0);
    }).join(" ");
  }

  function element(box, colourIndex, groupSize) {
    var div = document.createElement("div");
    div.className = "hub-box hub-box-" + box.shape + " hub-colour-"
      + (colourIndex > 0 ? colourIndex : 1);
    div.setAttribute("data-hub-box", String(box.id));
    div.setAttribute("data-hub-group", String(box.number));
    div.setAttribute("tabindex", "-1");
    div.setAttribute("role", "button");
    div.setAttribute("aria-label", "Box " + box.id);
    if (box.shape === "polygon") {
      var svg = document.createElementNS(SVG, "svg");
      svg.setAttribute("viewBox", "0 0 1 1");
      svg.setAttribute("preserveAspectRatio", "none");
      svg.setAttribute("class", "hub-box-shape");
      var polygon = document.createElementNS(SVG, "polygon");
      polygon.setAttribute("class", "hub-box-fill");
      polygon.setAttribute("points", polygonPoints(box.geometry));
      svg.appendChild(polygon);
      div.appendChild(svg);
    }
    div.appendChild(span("hub-box-hint", box.hint));
    div.appendChild(span("hub-box-question", box.question));
    if (groupSize >= 2) {
      div.appendChild(span("hub-box-group", "")).setAttribute("title", "In a group of " + groupSize + " boxes");
    }
    return div;
  }

  function place(node, box) {
    var b = bounds(box.geometry);
    node.style.left = percent(b.l);
    node.style.top = percent(b.t);
    node.style.width = percent(b.w);
    node.style.height = percent(b.h);
    var polygon = node.querySelector("polygon.hub-box-fill");
    if (polygon && box.geometry && Array.isArray(box.geometry.points)) {
      polygon.setAttribute("points", polygonPoints(box.geometry));
    }
  }

  // --- the question on the mask ----------------------------------------
  // Measured in one hidden block at the box's size at scale 1 with the
  // mask's 12 px font; the hint takes at most two lines above the question.
  var fitCache = new Map();
  var measure = null;

  function measureBlock() {
    if (measure && measure.isConnected) { return measure; }
    measure = document.createElement("div");
    measure.className = "hub-box-measure";
    measure.setAttribute("aria-hidden", "true");
    var style = measure.style;
    style.position = "absolute";
    style.visibility = "hidden";
    style.left = "-100000px";
    style.top = "0";
    style.pointerEvents = "none";
    style.fontSize = MEASURE_FONT_PX + "px";
    style.lineHeight = "1.2";
    style.whiteSpace = "pre-wrap";
    style.overflowWrap = "break-word";
    style.boxSizing = "border-box";
    style.padding = "0";
    measure.appendChild(document.createElement("div"));   // the hint
    measure.appendChild(document.createElement("div"));   // the question
    (document.body || document.documentElement).appendChild(measure);
    return measure;
  }

  function fits(box, pageWidth, pageHeight) {
    var question = String(box.question || "");
    if (!question.trim()) { return true; } if (/^[ \t]*\[photo:#?[0-9]{1,12}\][ \t]*$/m.test(question)) { return false; }   // a picture never fits
    var b = bounds(box.geometry);
    // The mask's 3 px border on every side and the words' 3 px side padding (pemacs-boxes.css) are not text room.
    var widthPx = b.w * pageWidth - 12, heightPx = b.h * pageHeight - 6;
    var key = JSON.stringify([question, box.hint || "", b, widthPx, heightPx]);
    var cached = fitCache.get(box.id);
    if (cached && cached.key === key) { return cached.fits; }
    var block = measureBlock();
    block.style.width = Math.max(1, widthPx) + "px";
    var hint = block.firstChild, text = block.lastChild;
    hint.textContent = "x";
    var line = hint.offsetHeight || MEASURE_FONT_PX * 1.2;
    hint.textContent = String(box.hint || "");
    text.textContent = question;
    var hintPx = box.hint ? Math.min(hint.offsetHeight, HINT_LINES * line) : 0;
    var answer = hintPx + text.offsetHeight <= heightPx + 0.5
      && text.scrollWidth <= widthPx + 0.5;
    fitCache.set(box.id, { key: key, fits: answer });
    return answer;
  }

  // --- handles ----------------------------------------------------------------

  function handle(name, left, top) {
    var node = document.createElement("div");
    node.className = "hub-box-handle";
    node.setAttribute("data-hub-handle", name);
    node.style.left = left + "%";
    node.style.top = top + "%";
    return node;
  }

  function handles(node, box) {
    clearHandles(node);
    if (box.shape === "polygon") {
      var b = bounds(box.geometry);
      box.geometry.points.forEach(function (p, i) {
        node.appendChild(handle("p" + i,
          round4(b.w > 0 ? (p[0] - b.l) / b.w * 100 : 0),
          round4(b.h > 0 ? (p[1] - b.t) / b.h * 100 : 0)));
      });
      return;
    }
    SIDES.forEach(function (side) {
      node.appendChild(handle(side, SIDE_AT[side][0], SIDE_AT[side][1]));
    });
  }

  function clearHandles(node) {
    Array.prototype.slice.call(node.querySelectorAll(".hub-box-handle"))
      .forEach(function (old) { old.remove(); });
  }

  // --- the sentence of a refusal ---------------------------------------------------

  function reason(status, body) {
    if (body && typeof body.sentence === "string" && body.sentence) {
      return body.sentence;
    }
    if (status === 0) {
      return "the hub could not be reached; check the connection.";
    }
    if (status === 401) { return "please log in to the hub again in another tab, then try again."; }
    if (status === 403) { return "the hub refused the request; open the page from the hub and try again."; }
    return status === 404 ? "that no longer exists; reload the page." : "the hub refused this; reload the page and try again.";
  }

  window.hubShapes = Object.freeze({
    SHAPES: SHAPES, COLOURS: COLOURS, MIN_SIDE: MIN_SIDE, CLOSE_PX: CLOSE_PX,
    CLOSE_PX_TOUCH: CLOSE_PX_TOUCH, MAX_POINTS: MAX_POINTS, DECIMALS: DECIMALS,
    round4: round4, toUnrotated: toUnrotated, toRotated: toRotated,
    pointer: pointer, normalize: normalize, bounds: bounds,
    groupBounds: groupBounds, contains: contains, rectOf: rectOf,
    shifted: shifted, resized: resized, regionDefault: regionDefault,
    colours: colours, element: element, place: place, fits: fits,
    handles: handles, clearHandles: clearHandles, reason: reason
  });
})();
