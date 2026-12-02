// rooms/hub2/www/pemacs/pemacs-textlayout.js — the question boxes' geometry: where a new one goes, how tall it must be.
// API: window.hubTextLayout (frozen): DEFAULT_WIDTH, GAP_LINES, FONT_PX, LINE, MARGIN, LIMIT, PAD_PX, SIDE_PX;
//   overlap(a, b), clamp(rect), layout(wanted, occupied, {step, margin, limit, prefer}) -> {rect, free},
//   measure(question, answer, widthPx) -> {bandPx, textPx, linePx},
//   height(question, answer, widthFraction, dims), lineFraction(dims), occupied(page) -> Promise<[rect]> (hubRegion.lines).
// Reads: window.hubRegion. createElement, style-property writes only. Posts nothing. ES2017.

(function () {
  "use strict";

  var DEFAULT_WIDTH = 0.32;     // a new box is a third of the page wide
  var GAP_LINES = 0.5;          // Tab's gap under the box, in lines
  var FONT_PX = 12;             // the hub's font at scale 1
  var LINE = 1.2;               // its line height
  var MARGIN = 0.004;           // every occupied rectangle grown by this much
  var LIMIT = 600;              // candidates tried before the layout gives up
  var PAD_PX = 12;              // the vertical chrome at scale 1: border 2 + 2, the band's 6 px grip and 1 px rule, the answer's 1 px
  var SIDE_PX = 12;             // the horizontal chrome: border 2 + 2 and the 4 px side paddings (pemacs-textboxes.css)
  var MIN_STEP = 0.005;
  var EPS = 1e-9;               // an edge that touches is no overlap
  var FAMILY = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  var CACHE_MAX = 500;

  function round4(x) {
    return Math.round(Number(x) * 10000) / 10000;
  }

  function finite(x) {
    return typeof x === "number" && isFinite(x);
  }

  function rect(l, t, w, h) {
    return { l: round4(l), t: round4(t), w: round4(w), h: round4(h) };
  }

  // A rectangle inside the page: its sides at most 1, its corner moved so it
  // lies on the page.
  function clamp(r) {
    var w = Math.min(Math.max(Number(r.w) || 0, 0), 1);
    var h = Math.min(Math.max(Number(r.h) || 0, 0), 1);
    var l = Math.min(Math.max(Number(r.l) || 0, 0), 1 - w);
    var t = Math.min(Math.max(Number(r.t) || 0, 0), 1 - h);
    return rect(l, t, w, h);
  }

  function area(r) {
    return Math.max(0, r.w) * Math.max(0, r.h);
  }

  // The intersection's area over the smaller rectangle's area (0 when they
  // only touch or lie apart).
  function overlap(a, b) {
    if (!a || !b) { return 0; }
    var w = Math.min(a.l + a.w, b.l + b.w) - Math.max(a.l, b.l);
    var h = Math.min(a.t + a.h, b.t + b.h) - Math.max(a.t, b.t);
    if (w <= EPS || h <= EPS) { return 0; }
    var smaller = Math.min(area(a), area(b));
    return smaller > 0 ? Math.min(1, (w * h) / smaller) : 0;
  }

  function grown(list, margin) {
    var out = [];
    (list || []).forEach(function (r) {
      if (r && [r.l, r.t, r.w, r.h].every(finite)) {
        out.push({ l: r.l - margin, t: r.t - margin, w: r.w + 2 * margin, h: r.h + 2 * margin });
      }
    });
    return out;
  }

  // The offsets k × step on one side of `from` up to the page's edge `last`
  // (the corner's last place): every one inside, then one clamped onto the
  // edge when the run did not end on it.
  function side(from, step, last, sign, every) {
    var out = [];
    for (var k = 1; ; k += 1) {
      var at = from + sign * k * every * step;
      if (sign > 0 ? at >= last : at <= 0) { out.push((sign > 0 ? last : 0) - from); break; }
      out.push(at - from);
    }
    return out;
  }

  // The column offsets of a row: 0, +2 step, -2 step, +4 step, …
  function columns(wanted, step) {
    var right = side(wanted.l, step, 1 - wanted.w, 1, 2);
    var left = side(wanted.l, step, 1 - wanted.w, -1, 2);
    var out = [0];
    for (var i = 0; i < Math.max(right.length, left.length); i += 1) {
      if (i < right.length) { out.push(right[i]); }
      if (i < left.length) { out.push(left[i]); }
    }
    return out;
  }

  // The row offsets in the order "down": 0, every row below to the page's
  // bottom, then every row above to its top.
  function rows(wanted, step) {
    return [0].concat(side(wanted.t, step, 1 - wanted.h, 1, 1), side(wanted.t, step, 1 - wanted.h, -1, 1));
  }

  function candidates(wanted, step, prefer) {
    var seen = {}, out = [], cols = columns(wanted, step);
    rows(wanted, step).forEach(function (dy) {
      cols.forEach(function (dx) {
        var c = clamp({ l: wanted.l + dx, t: wanted.t + dy, w: wanted.w, h: wanted.h });
        var key = c.l + ":" + c.t;
        if (seen[key]) { return; }
        seen[key] = true;
        out.push({ rect: c, order: out.length, distance: Math.pow(c.l - wanted.l, 2) + Math.pow(c.t - wanted.t, 2) });
      });
    });
    if (prefer === "near") {   // the same candidates by distance; a tie keeps the order "down" (the row below first)
      out.sort(function (a, b) { return a.distance - b.distance || a.order - b.order; });
    }
    return out;
  }

  // The auto-layout: the first candidate that overlaps none of the
  // occupied rectangles grown by the margin, else the wanted rectangle
  // clamped into the page with free false.
  function layout(wanted, occupied, options) {
    var o = options || {};
    var want = clamp(wanted || {});
    var step = finite(o.step) && o.step > 0 ? o.step : Math.max(want.h / 3, MIN_STEP);
    var margin = finite(o.margin) && o.margin >= 0 ? o.margin : MARGIN;
    var limit = finite(o.limit) && o.limit > 0 ? Math.floor(o.limit) : LIMIT;
    var blocked = grown(occupied, margin);
    var list = candidates(want, step, o.prefer === "near" ? "near" : "down");
    for (var i = 0; i < list.length && i < limit; i += 1) {
      var c = list[i].rect, clean = true;
      for (var j = 0; j < blocked.length && clean; j += 1) {
        if (overlap(c, blocked[j]) > 0) { clean = false; }
      }
      if (clean) { return { rect: c, free: true }; }
    }
    return { rect: want, free: false };
  }

  // --- the text's heights at scale 1 --------------------------------
  var block = null, cache = new Map();

  function measureBlock() {
    if (block && block.isConnected) { return block; }
    block = document.createElement("div");
    block.className = "hub-textbox-measure";
    block.setAttribute("aria-hidden", "true");
    var style = block.style;
    style.position = "absolute";
    style.visibility = "hidden";
    style.left = "-100000px";
    style.top = "0";
    style.pointerEvents = "none";
    style.font = FONT_PX + "px/" + LINE + " " + FAMILY;
    style.whiteSpace = "pre-wrap";
    style.overflowWrap = "break-word";
    style.boxSizing = "border-box";
    style.padding = "0";
    block.appendChild(document.createElement("div")).style.fontWeight = "bold";   // the band
    block.appendChild(document.createElement("div"));                             // the answer
    (document.body || document.documentElement).appendChild(block);
    return block;
  }

  // A text ending in a new line shows one more line in a field.
  function shown(text) {
    var s = String(text || "");
    return /\n$/.test(s) ? s + "\u200b" : s;
  }

  function measure(question, answer, widthPx) {
    var key = JSON.stringify([String(question || ""), String(answer || ""), Number(widthPx) || 0]);
    if (cache.has(key)) { return cache.get(key); }
    var m = measureBlock(), band = m.firstChild, text = m.lastChild, fallback = FONT_PX * LINE;
    m.style.width = Math.max(1, (Number(widthPx) || 0) - SIDE_PX) + "px";
    text.textContent = "x";
    var linePx = text.offsetHeight || fallback;
    band.textContent = String(question || "") ? shown(question) : "x";
    var bandPx = band.offsetHeight || linePx;
    text.textContent = shown(answer);
    var textPx = Math.max(String(answer || "") ? text.offsetHeight : 0, 2 * linePx);
    band.textContent = "";
    text.textContent = "";
    var answerOf = { bandPx: bandPx, textPx: textPx, linePx: linePx };
    if (cache.size >= CACHE_MAX) { cache.clear(); }
    cache.set(key, answerOf);
    return answerOf;
  }

  // The share of the page's height a box of this width needs: the band, the
  // answer's lines (at least two) and the paddings.
  function height(question, answer, widthFraction, dims) {
    var m = measure(question, answer, Number(widthFraction) * dims.pageWidth);
    var px = Math.max(m.bandPx + m.textPx + PAD_PX, m.bandPx + 2 * m.linePx + PAD_PX);
    return round4(px / dims.pageHeight);
  }

  function lineFraction(dims) {
    return LINE * FONT_PX / dims.pageHeight;
  }

  // The page's text lines as rectangles (pemacs-region.js's lines(page)):
  // [] without the region script, on a refusal or for a page without
  // text; a rectangle outside 0..1 is dropped. The caller adds the boxes.
  function occupied(pageNumber) {
    var region = window.hubRegion;
    if (!region || typeof region.lines !== "function") { return Promise.resolve([]); }
    return Promise.resolve().then(function () { return region.lines(pageNumber); }).then(function (list) {
      return (Array.isArray(list) ? list : []).filter(function (r) {
        return r && [r.l, r.t, r.w, r.h].every(function (n) { return finite(n) && n >= 0 && n <= 1; });
      }).map(function (r) { return rect(r.l, r.t, r.w, r.h); });
    }, function () { return []; });
  }

  window.hubTextLayout = Object.freeze({
    DEFAULT_WIDTH: DEFAULT_WIDTH, GAP_LINES: GAP_LINES, FONT_PX: FONT_PX, LINE: LINE,
    MARGIN: MARGIN, LIMIT: LIMIT, PAD_PX: PAD_PX, SIDE_PX: SIDE_PX,
    overlap: overlap, clamp: clamp, layout: layout,
    measure: measure, height: height, lineFraction: lineFraction, occupied: occupied
  });
}());
