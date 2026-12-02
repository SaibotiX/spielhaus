// rooms/hub2/www/pemacs/pemacs-textdraw.js — Keyboard mode's drawing: the rectangles Enter and Shift+Enter make over the marked words, their padding and the trim of a stored neighbour.
// Stored boxes read as {id, kind, shape, rect}.
// Rules: each run's rectangle (the union of its words through hubTextCursor.rectOf) is padded PAD_Y of the entry's height
// above and below and PAD_X left and right; between stacked runs sharing an x range the growth is clipped to half their
// gap less CLIP, overlapping runs split at the middle; every rectangle clamped to the page. The trim: a stored rect of
// kind "box" on the neighbouring row above or below (orphans passed over), sharing an x range and overlapping by at most
// the padding's reach (2 x PAD_Y x the taller row's height + the bare rows' overlap + CLIP), moves to the middle of the
// overlap, CLIP apart from the new rectangle, which moves too; never a box in the same row's band, a nested one, a
// question box, an ellipse or a polygon; a trim leaving either side under MIN_SIDE is left out.
// Each rectangle: its trims through hubBoxes.editFields(id, {geometry}) (one step each), then its create through the
// editor's drawFrom(key, "rect", geometry, {kind: "box", select: false, number}) (one group per Enter); a refusal stops,
// the trims of that rectangle taken back through the editor's undo.
// API window.hubTextDraw (frozen): PAD_Y, PAD_X, CLIP; grown(model, runs, rects) -> [{run, rect}];
// trim(items, stored, model, options) -> [{run, last, rect, trims}] (options.exclude ids, options.rows {row: rect});
// layout(page, runs, one, options) -> Promise<[{run, rect, trims}]>; draw(one, options) -> Promise<[box]>
// (options.from a position: runs from it to the point, the mark kept; options.select false: nothing selected).
// Reads hubTextCursor (modelOf, rectOf, position, mark, runs, setMark, place, isOn), hubBoxes (editor: drawFrom,
// select, undo; boxes, layerOf, mode, editFields), hubShapes (normalize, bounds, round4), hubViewer (app, say).
// Registers no key; posts only through the host; stores nothing. ES2017.

(function () {
  "use strict";

  var PAD_Y = 0.15, PAD_X = 0.1, CLIP = 0.0001;
  var TOO_SMALL = "Too small for a box.", PAGES = "Mark and cursor are on different pages.";
  var UPRIGHT = "Turn the page upright first.", NO_RENDER = "The page did not render.";
  var PAGE = { l: 0, t: 0, w: 1, h: 1 };
  var st = { drawing: false };

  function cursor() { return window.hubTextCursor || null; }
  function host() { return window.hubBoxes || null; }
  function shapes() { return window.hubShapes; }
  function say(text, cls) { window.hubViewer.say(text, cls || ""); }
  function rotated() { var a = window.hubViewer.app(); return !!a && !!a.pdfViewer && (Number(a.pdfViewer.pagesRotation) || 0) !== 0; }
  function at(page, line, word) { return { page: page, line: line, word: word }; }
  function before(a, b) { return a.page < b.page || (a.page === b.page && (a.line < b.line || (a.line === b.line && a.word <= b.word))); }
  function ordered(a, b) { return before(a, b) ? [a, b] : [b, a]; }
  function union(rects) {
    var l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
    rects.forEach(function (x) { l = Math.min(l, x.l); t = Math.min(t, x.t); r = Math.max(r, x.l + x.w); b = Math.max(b, x.t + x.h); });
    return rects.length ? { l: l, t: t, w: r - l, h: b - t } : null;
  }
  function clamp(r, b) {   // the rectangle kept inside `b` (the page without it)
    b = b || PAGE;
    var l = Math.max(b.l, r.l), t = Math.max(b.t, r.t);
    return { l: l, t: t, w: Math.min(b.l + b.w, r.l + r.w) - l, h: Math.min(b.t + b.h, r.t + r.h) - t };
  }
  function inside(a, b) { return a.l >= b.l && a.t >= b.t && a.l + a.w <= b.l + b.w && a.t + a.h <= b.t + b.h; }
  function reach(a, b) { return a && b ? Math.max(0, Math.min(a.t + a.h, b.t + b.h) - Math.max(a.t, b.t)) : 0; }   // two bare rectangles' vertical overlap
  function geometryOf(box) { return typeof box.geometry === "string" ? JSON.parse(box.geometry) : box.geometry; }
  // The union of a run's words' rectangles through the cursor (null without one).
  function runRect(page, run) {
    var rects = [];
    for (var w = run.from; w <= run.to; w += 1) { var r = cursor().rectOf(at(page, run.line, w)); if (r) { rects.push(r); } }
    return union(rects);
  }
  // The bare rectangle of a row: the union of its entries' words through the cursor (null without one).
  function rowRect(page, model, row) {
    var rects = [];
    model.lines.forEach(function (e, line) {
      var r = e.row === row && e.words.length ? runRect(page, { line: line, from: 0, to: e.words.length - 1 }) : null;
      if (r) { rects.push(r); }
    });
    return union(rects);
  }
  // Every stored box of the page as the trim reads it: {id, kind, shape, rect} with the bounds in fractions.
  function storedOf(page) {
    return host().boxes().filter(function (box) { return Number(box.page) === page; }).map(function (box) {
      return { id: box.id, kind: box.kind || "box", shape: box.shape, rect: shapes().bounds(geometryOf(box)) };
    });
  }

  // --- the padding -----------------------------------------------------------------------------------------
  // One page's runs as padded rectangles: PAD_Y of the entry's height above and below, PAD_X left and right (the
  // height in fractions of each axis); between two stacked runs on a shared x range the vertical growth is clipped
  // to half their gap less CLIP, never below zero, and two that already overlap (a word's Range is taller than the
  // line pitch) are split at the middle of the overlap, CLIP apart, so no drawn box overlaps another; runs side by
  // side in two columns are left alone. In reading order, so a refusal knows what is left.
  function grown(model, runs, rects) {
    var out = [];
    runs.forEach(function (run, k) {
      var h = model.lines[run.line].h;
      if (rects[k]) { out.push({ k: k, rect: rects[k], px: PAD_X * h / model.width, top: PAD_Y * h / model.height, bottom: PAD_Y * h / model.height }); }
    });
    out.sort(function (a, b) { return a.rect.t - b.rect.t; });
    out.forEach(function (down, k) {
      out.slice(0, k).forEach(function (up) {
        var end = up.rect.t + up.rect.h, half = Math.max(0, (down.rect.t - end) / 2 - CLIP), stacked = down.rect.t >= up.rect.t + up.rect.h / 2;
        var across = up.rect.l - up.px < down.rect.l + down.rect.w + down.px && down.rect.l - down.px < up.rect.l + up.rect.w + up.px;
        if (!stacked || !across) { return; }
        if (down.rect.t < end) {   // they already overlap: both cut at the overlap's middle (a negative pad shrinks)
          var middle = (down.rect.t + end) / 2;
          up.bottom = Math.min(up.bottom, middle - end - CLIP / 2); down.top = Math.min(down.top, down.rect.t - middle - CLIP / 2);
        } else { up.bottom = Math.min(up.bottom, half); down.top = Math.min(down.top, half); }
      });
    });
    out.sort(function (a, b) { return a.k - b.k; });
    return out.map(function (o) { return { run: runs[o.k], rect: clamp({ l: o.rect.l - o.px, t: o.rect.t - o.top, w: o.rect.w + 2 * o.px, h: o.rect.h + o.top + o.bottom }) }; });
  }

  // --- the neighbour trim ---------------------------------------------------------------------------------
  function bandOf(model, row) {   // a row's band in page fractions, as the cursor's under() reads a line: [top − 0.25 h, top + 1.25 h]
    var lo = Infinity, hi = -Infinity, tall = 0;
    model.lines.forEach(function (e) {
      if (e.row !== row) { return; }
      var top = 1 - (e.y + e.h) / model.height, h = e.h / model.height;
      lo = Math.min(lo, top - 0.25 * h); hi = Math.max(hi, top + 1.25 * h); tall = Math.max(tall, e.h);
    });
    return { lo: lo, hi: hi, h: tall };
  }
  function neighbourRow(model, row, dir) {   // the nearest row in that direction holding body items (orphans passed over)
    var found = null;
    model.lines.forEach(function (e) {
      if (e.orphan || (dir < 0 ? e.row >= row : e.row <= row)) { return; }
      if (found === null || (dir < 0 ? e.row > found : e.row < found)) { found = e.row; }
    });
    return found;
  }
  // The planned rectangles against the page's stored boxes: each item {run, last, rect} comes back with its rect
  // moved and its trims [{id, rect}]; a stored box trimmed by two items keeps the tighter result (applied in order).
  function trim(items, stored, model, options) {
    var o = options || {}, exclude = o.exclude || [], rows = o.rows || {}, current = new Map();
    stored = stored.filter(function (s) { return exclude.indexOf(s.id) === -1; });   // never trimmed
    stored.forEach(function (s) { current.set(s.id, s.rect); });
    return items.map(function (item) {
      var e = model.lines[item.run.line], eLast = item.last ? model.lines[item.last.line] : e, rect = item.rect, trims = [];
      var own = bandOf(model, e.row), ownLast = bandOf(model, eLast.row);
      var sides = [{ row: neighbourRow(model, e.row, -1), rowH: e.h, upper: true }, { row: neighbourRow(model, eLast.row, 1), rowH: eLast.h, upper: false }];
      stored.forEach(function (s) {
        var sr = current.get(s.id), my = sr.t + sr.h / 2, nt = rect.t, nh = rect.h, depth, y;
        if (s.kind !== "box" || s.shape !== "rect") { return; }
        if (!(sr.l < rect.l + rect.w && sr.l + sr.w > rect.l && sr.t < nt + nh && sr.t + sr.h > nt)) { return; }
        if (inside(rect, sr) || inside(sr, rect)) { return; }
        if ((my >= own.lo && my <= own.hi) || (my >= ownLast.lo && my <= ownLast.hi) || (item.last && nt <= my && my <= nt + nh)) { return; }
        sides.forEach(function (side) {
          if (side.row === null) { return; }
          var band = bandOf(model, side.row), a, b;
          if (my < band.lo || my > band.hi) { return; }
          depth = Math.min(nt + nh, sr.t + sr.h) - Math.max(nt, sr.t);
          // the padding's reach: both pads, the overlap the two rows' bare rectangles already have, CLIP for 4 decimals
          if (depth > 2 * PAD_Y * Math.max(side.rowH, band.h) / model.height + reach(item.bare, rows[side.row]) + CLIP) { return; }
          y = (Math.max(nt, sr.t) + Math.min(nt + nh, sr.t + sr.h)) / 2;
          if (side.upper) { a = { l: sr.l, t: sr.t, w: sr.w, h: y - CLIP / 2 - sr.t }; b = { l: rect.l, t: y + CLIP / 2, w: rect.w, h: rect.t + rect.h - y - CLIP / 2 }; }
          else { a = { l: sr.l, t: y + CLIP / 2, w: sr.w, h: sr.t + sr.h - y - CLIP / 2 }; b = { l: rect.l, t: rect.t, w: rect.w, h: y - CLIP / 2 - rect.t }; }
          if (!shapes().normalize("rect", a) || !shapes().normalize("rect", b)) { return; }   // under MIN_SIDE: left out, never posted
          sr = a; rect = b;
          current.set(s.id, sr); trims.push({ id: s.id, rect: sr });
        });
      });
      return item.last ? { run: item.run, last: item.last, rect: rect, trims: trims } : { run: item.run, rect: rect, trims: trims };
    });
  }
  // The rectangles Enter would post for the page's runs: grown, one under MIN_SIDE dropped and counted (`small`),
  // then trimmed against the page's stored
  // boxes (the excluded ones left out first) with the neighbouring rows' bare rectangles; `one` the union as one item.
  function plan(page, runs, one, options) {
    var c = cursor(), exclude = (options && options.exclude) || [];
    if (!c || !host() || !runs.length) { return Promise.resolve({ items: [], small: 0 }); }
    return c.modelOf(page).then(function (model) {
      var rects = runs.map(function (run) { return runRect(page, run); }), items = grown(model, runs, rects), small = 0, rows = {};
      var stored = storedOf(page).filter(function (s) { return exclude.indexOf(s.id) === -1; });
      if (one) { items = items.length ? [{ run: items[0].run, last: items[items.length - 1].run, rect: union(items.map(function (d) { return d.rect; })), bare: union(rects.filter(Boolean)) }] : []; }
      else { items = items.map(function (d) { return { run: d.run, rect: d.rect, bare: rects[runs.indexOf(d.run)] }; }); }
      items = items.filter(function (d) { if (shapes().normalize("rect", d.rect)) { return true; } small += 1; return false; });
      items.forEach(function (d) {
        var e = model.lines[d.run.line], eLast = d.last ? model.lines[d.last.line] : e;
        [neighbourRow(model, e.row, -1), neighbourRow(model, eLast.row, 1)].forEach(function (row) {
          if (row !== null && !(row in rows)) { rows[row] = rowRect(page, model, row); }
        });
      });
      return { items: trim(items, stored, model, { exclude: exclude, rows: rows }), small: small };
    });
  }
  function layout(page, runs, one, options) { return plan(page, runs, one, options).then(function (p) { return p.items; }); }

  // --- the posts ---------------------------------------------------------------------------------
  function layerKey(page) { var layer = host().layerOf(page); return layer ? layer.getAttribute("data-hub-key") || String(page) : String(page); }
  // The jobs in order: each job's trims through editFields (one "resize" step each), right after them its create
  // through the editor's drawFrom, the first with the host's number, the rest with the first stored box's, so one
  // Enter is one group; a refused trim or create stops the loop with the boxes stored so far, and the refused job's
  // trims already posted are taken back through the editor's undo, one per trim.
  function post(jobs) {
    var h = host(), editor = h.editor(), boxes = [], number = null, posted = 0;
    return jobs.reduce(function (work, job) {
      return work.then(function () {
        posted = 0;
        return job.trims.reduce(function (step, t) {
          return step.then(function () { return t.geometry ? h.editFields(t.id, { geometry: t.geometry }) : null; })
            .then(function (stored) { if (!stored) { throw new Error("trim refused"); } posted += 1; });
        }, Promise.resolve());
      }).then(function () {
        var options = { kind: "box", select: false };
        if (boxes.length) { options.number = number; }
        return editor.drawFrom(job.key, "rect", job.geometry, options).then(function (stored) {
          if (!boxes.length) { number = stored.number; }
          boxes.push(stored);
        });
      });
    }, Promise.resolve()).then(function () { return { boxes: boxes, refused: false }; }, function () {
      for (var k = 0; k < posted; k += 1) { editor.undo(); }
      return { boxes: boxes, refused: true };
    });
  }
  // After a refusal part-way the mark moves to the first run not stored (the cursor to the far end when it stood
  // before), so the next Enter posts only the rest.
  function rest(from, end) {
    var c = cursor(), p = c.position();
    c.setMark(from);
    if (p && before(p, from) && !before(from, p)) { c.place(end, false); }
  }
  function settle(boxes) { st.drawing = false; return boxes; }
  function draw(one, options) {
    var c = cursor(), h = host(), o = options || {}, from = o.from || null, point = c && h ? c.position() : null;
    if (!point || !c.isOn() || !h.editor() || h.mode() !== "edit" || st.drawing) { return Promise.resolve([]); }
    if (rotated()) { say(UPRIGHT, "refused"); return Promise.resolve([]); }
    var pair = ordered(from || c.mark() || point, point), a = pair[0], b = pair[1], pages = [];
    if (one && a.page !== b.page) { say(PAGES, "refused"); return Promise.resolve([]); }
    for (var p = a.page; p <= b.page; p += 1) { pages.push(p); }
    st.drawing = true;
    return Promise.all(pages.map(c.modelOf)).then(function () {
      var runs = from ? c.runs(from) : c.runs();
      return Promise.all(pages.map(function (page) { return plan(page, runs.filter(function (run) { return run.page === page; }), one, {}); }));
    }).then(function (perPage) {
      var jobs = [], small = 0, s = shapes();
      perPage.forEach(function (planned, k) {
        small += planned.small;
        planned.items.forEach(function (d) {
          var page = pages[k], geometry = s.normalize("rect", d.rect);
          if (!geometry) { small += 1; return; }
          jobs.push({ key: layerKey(page), geometry: geometry, from: at(page, d.run.line, d.run.from),
            trims: d.trims.map(function (t) { return { id: t.id, geometry: s.normalize("rect", t.rect) }; }) });
        });
      });
      if (small) { say(TOO_SMALL, "refused"); }
      if (!jobs.length) { return []; }
      return post(jobs).then(function (result) {
        var n = result.boxes.length, count = n + (n === 1 ? " box drawn." : " boxes drawn.");
        if (!c.isOn() || h.mode() !== "edit") { say(count); return result.boxes; }    // left meanwhile: the count only
        if (!result.refused && !from) { c.setMark(null); }   // before the select focuses the Question: the mirror goes first
        if (n && o.select !== false) { h.editor().select(result.boxes.map(function (box) { return box.id; }), "drawn"); }
        if (result.refused) { if (n && !from) { rest(jobs[n].from, b); } say("Not saved: " + n + " of " + jobs.length + " boxes drawn.", "refused"); }
        else { say(count); }
        return result.boxes;
      });
    }, function () { say(NO_RENDER, "refused"); return []; }).then(settle, function () { return settle([]); });
  }

  window.hubTextDraw = Object.freeze({ PAD_Y: PAD_Y, PAD_X: PAD_X, CLIP: CLIP, grown: grown, trim: trim, layout: layout, draw: draw });
}());
