// rooms/hub2/www/pemacs/pemacs-region.js — the live pictures and the text of a box's page.
// A group's picture is one part per page (the paragraph around its members, else a margin of 8 %), stacked top to bottom; PNG/JPEG encoded
// with canvas.toBlob; text(page) gives a page's text and find(page, term) the rectangles of a term on it.
// API: window.hubRegion (frozen)
//   pageOf(n) -> Promise<{pdfPage, width, height, number}> (from the document, never from a rendered view)
//   render(page, region, mode, maxPx) -> Promise<Blob> (PNG of a region, no masks, long side <= maxPx or 2,000)
//   pagePicture(page, mode, maxPx) -> Promise<Blob> (JPEG of the whole page at rotation 0, long side <= maxPx or 2,000)
//   lines(page) -> Promise<[rect]> (text lines in fractions through hubTextLines.lines, cached per page)
//   block(lines, bounds, pageHeight), paragraph(page, bounds), regionOf(box) -> Promise<rect>
//   prepare(box, {width}), answer(box, {width, masked}) -> Promise<canvas> (the group's parts, clipped to nothing, the masks
//     as the page stands: every hidden or asked box outside the group grey; masked true paints the group in its colour,
//     false paints no mask; the canvas carries `region` and `place` of the part holding the box), forget(key)
//   text(page) -> Promise<string> (getTextContent in stream order, a line break at each end of line)
//   find(page, term) -> Promise<[{l, t, w, h}]> (where the term's words lie: whole words, case and spaces ignored)
// Reads: hubViewer.app(), hubBoxes (boxes, stateOf, pageView), hubShapes, hubBoxOrder, hubTextLines, pdfjsLib.
// Nothing is posted; canvases live in memory only, each under 4,096 px a side. createElement, style-property writes only. ES2017.

(function () {
  "use strict";

  var LONGEST = 2000;          // a picture's long side
  var CANVAS_MAX = 4000;       // every canvas under 4,096 px a side (a mobile browser limit)
  var MASK = "#8f8f9d";        // the neutral mask of another group's hidden box
  var MAX_DPR = 2;
  var PARTS_KEPT = 12;         // the answer parts cached for the file's session
  var MARGIN_PERCENT = 8, GAP_PX = 16;   // a part's margin without a paragraph; the gap between two pages' parts (photo px)
  var HUES = ["#1f6feb", "#d1242f", "#1a7f37", "#9a6700", "#8250df", "#bf3989", "#0a7a8a", "#55790d"];   // pemacs-boxes.css .hub-colour-1 … 8
  var NEAR_HEIGHTS = 1, BLOCK_GAP = 1.5, OVERLAP_SHARE = 0.3, BLOCK_SHARE = 0.5, PAD_SHARE = 0.5;
  var lineCache = new Map();   // "version:page" -> Promise<lines>
  var partCache = new Map();   // key -> Promise<{canvas, rect}>

  // --- small helpers ------------------------------------------------------

  function round4(x) { return window.hubShapes.round4(x); }
  // The open file: the store's key (a local file has no version), else the viewer's version.
  function fileKey() {
    var s = window.pemacsStore, d = s && typeof s.document === "function" ? s.document() : null, v = window.hubViewer;
    return (d && d.key ? d.key : "") + "|" + (v && typeof v.base === "function" ? String(v.base()) : "");
  }
  function clamp(x, low, high) { return Math.min(high, Math.max(low, x)); }
  function allBoxes() { var list = window.hubBoxes.boxes(); return Array.isArray(list) ? list : []; }
  function geometryOf(box) { var g = box.geometry; return typeof g === "string" ? JSON.parse(g) : g; }
  function boundsOf(box) { return window.hubShapes.bounds(geometryOf(box)); }
  // The members of the box's group on its page, by id.
  function groupOn(box) {
    var list = allBoxes().filter(function (b) {
      return b.number === box.number && b.page === box.page;
    });
    if (!list.some(function (b) { return b.id === box.id; })) { list.push(box); }
    return list.sort(function (a, b) { return a.id - b.id; });
  }
  // The members of the box's group on every page, by page then id.
  function groupAll(box) {
    var list = allBoxes().filter(function (b) { return b.number === box.number; });
    if (!list.some(function (b) { return b.id === box.id; })) { list.push(box); }
    return list.sort(function (a, b) { return a.page - b.page || a.id - b.id; });
  }
  function byId(id) { return allBoxes().filter(function (b) { return b.id === Number(id); })[0] || null; }
  function margin() { return MARGIN_PERCENT; }   // the group's margin, a share of the page's width
  function annotationMode(mode) {
    var modes = window.pdfjsLib && window.pdfjsLib.AnnotationMode;
    if (typeof mode === "number") { return mode; }
    return modes ? modes.ENABLE_STORAGE : 2;
  }
  function rectOf(l, t, r, b) {
    l = clamp(l, 0, 1); t = clamp(t, 0, 1); r = clamp(r, 0, 1); b = clamp(b, 0, 1);
    return { l: round4(l), t: round4(t), w: round4(r - l), h: round4(b - t) };
  }
  function union(a, b) {
    if (!a || !b) { return a || b; }
    return rectOf(Math.min(a.l, b.l), Math.min(a.t, b.t), Math.max(a.l + a.w, b.l + b.w), Math.max(a.t + a.h, b.t + b.h));
  }
  function canvas(width, height) {
    var made = document.createElement("canvas");
    made.width = Math.max(1, Math.round(width));
    made.height = Math.max(1, Math.round(height));
    var context = made.getContext("2d");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, made.width, made.height);
    return made;
  }
  function release(made) { if (made) { made.width = 0; made.height = 0; } }

  // --- the page and its drawing ---------------------------------------------

  // The page's pdf.js page and its base size at rotation 0, from the document (never from a page view).
  async function pageOf(pageNumber) {
    var app = window.hubViewer.app();
    if (!app || !app.pdfDocument) { throw new Error("no file"); }
    var pdfPage = await app.pdfDocument.getPage(pageNumber);
    var base = pdfPage.getViewport({ scale: 1, rotation: 0 });
    return { pdfPage: pdfPage, width: base.width, height: base.height, number: pageNumber };
  }
  // The rect of the page drawn into `out` at `scale`: the built path moves the page by a negative viewport offset;
  // a failing render falls back to the whole page drawn and cropped.
  async function draw(page, rect, scale, mode, out) {
    var x = rect.l * page.width, y = rect.t * page.height, w = rect.w * page.width, h = rect.h * page.height;
    var mark = annotationMode(mode), whole = null;
    try {
      var viewport = page.pdfPage.getViewport({ scale: scale, rotation: 0, offsetX: -x * scale, offsetY: -y * scale });
      await page.pdfPage.render({ canvasContext: out.getContext("2d"), viewport: viewport, intent: "display",
        annotationMode: mark, background: "#fff" }).promise;
    } catch (error) {
      var full = Math.min(scale, CANVAS_MAX / Math.max(page.width, page.height, 1));
      whole = canvas(page.width * full, page.height * full);
      try {
        await page.pdfPage.render({ canvasContext: whole.getContext("2d"), viewport: page.pdfPage.getViewport(
          { scale: full, rotation: 0 }), intent: "display", annotationMode: mark, background: "#fff" }).promise;
        out.getContext("2d").drawImage(whole, x * full, y * full, w * full, h * full, 0, 0, out.width, out.height);
      } finally {
        release(whole);
      }
    }
    return out;
  }
  // A canvas as a Blob of the type.
  function encode(out, type) {
    return new Promise(function (resolve, reject) {
      out.toBlob(function (blob) { if (blob) { resolve(blob); } else { reject(new Error("no picture")); } }, type, type === "image/jpeg" ? 0.85 : undefined);
    });
  }
  function longest(maxPx) { var n = Number(maxPx); return n > 0 ? Math.min(n, CANVAS_MAX - 1) : LONGEST; }
  // A region of the page as a PNG blob, without masks, its long side at most maxPx (2,000 without one).
  async function render(pageNumber, region, mode, maxPx) {
    var page = await pageOf(pageNumber);
    var long = Math.max(region.w * page.width, region.h * page.height, 1);
    var scale = Math.min(2, longest(maxPx) / long, (CANVAS_MAX - 1) / long);
    var out = canvas(region.w * page.width * scale, region.h * page.height * scale);
    try {
      await draw(page, region, scale, mode, out);
      return await encode(out, "image/png");
    } finally {
      release(out);
    }
  }
  // The whole page at rotation 0, its long side at most maxPx (2,000 without one), as a JPEG.
  async function pagePicture(pageNumber, mode, maxPx) {
    var page = await pageOf(pageNumber);
    var long = Math.max(page.width, page.height, 1);
    var scale = Math.min(longest(maxPx) / long, (CANVAS_MAX - 1) / long);
    var out = canvas(page.width * scale, page.height * scale);
    try {
      await page.pdfPage.render({ canvasContext: out.getContext("2d"), viewport: page.pdfPage.getViewport(
        { scale: scale, rotation: 0 }), intent: "display", annotationMode: annotationMode(mode), background: "#fff" }).promise;
      return await encode(out, "image/jpeg");
    } finally {
      release(out);
    }
  }

  // --- the text lines --------------------------------------------------

  // The glyphs of the text content as the vendored text layer places them: PDF points (x, an upward y, w, h, size) for
  // the engine, as the cursor's items carry them, and the fractions of the unrotated page under `rect`.
  function glyphs(page, content) {
    var viewport = page.pdfPage.getViewport({ scale: 1, rotation: 0 });
    var vw = viewport.width || 1, vh = viewport.height || 1, found = [];
    (content.items || []).forEach(function (item) {
      if (typeof item.str !== "string" || !item.str.trim() || !(item.width > 0) || !Array.isArray(item.transform)) { return; }
      var tx = window.pdfjsLib.Util.transform(viewport.transform, item.transform);
      if (Math.abs(tx[1]) > 0.001 || Math.abs(tx[2]) > 0.001) { return; }        // rotated text
      var fh = Math.hypot(tx[2], tx[3]);
      if (!(fh > 0)) { return; }
      found.push({ str: item.str, x: tx[4], y: -tx[5], w: item.width, h: fh, size: fh,
        rect: { l: tx[4] / vw, t: (tx[5] - fh) / vh, w: item.width / vw, h: fh / vh } });
    });
    return found;
  }
  // The engine's entries (hubTextLines.lines: the baseline rule, the attached items and the segments), each
  // the union of its items' `rect`; the lines sorted top to bottom, then left to right.
  function groupLines(list) {
    var lines = window.hubTextLines.lines(list).map(function (grouped) {
      var line = null;
      grouped.items.forEach(function (g) {
        var r = g.rect, right, b;
        if (!line) { line = { l: r.l, t: r.t, w: r.w, h: r.h }; return; }
        right = Math.max(line.l + line.w, r.l + r.w); b = Math.max(line.t + line.h, r.t + r.h);
        line.l = Math.min(line.l, r.l); line.t = Math.min(line.t, r.t); line.w = right - line.l; line.h = b - line.t;
      });
      return line;
    });
    return lines.sort(function (a, b) { return a.t - b.t || a.l - b.l; }).map(function (c) {
      return rectOf(c.l, c.t, c.l + c.w, c.t + c.h);
    });
  }
  function lines(pageNumber) {
    var key = fileKey() + ":" + pageNumber;
    if (!lineCache.has(key)) {
      var promise = pageOf(pageNumber).then(function (page) {
        return page.pdfPage.getTextContent().then(function (content) { return groupLines(glyphs(page, content)); });
      });
      promise.catch(function () { lineCache.delete(key); });
      lineCache.set(key, promise);
    }
    return lineCache.get(key);
  }
  function median(values) {
    var sorted = values.slice().sort(function (a, b) { return a - b; }), n = sorted.length;
    return n ? (n % 2 ? sorted[(n - 1) / 2] : (sorted[n / 2 - 1] + sorted[n / 2]) / 2) : 0;
  }
  function overlapX(a, b) {      // the horizontal overlap as a share of the narrower
    var span = Math.min(a.l + a.w, b.l + b.w) - Math.max(a.l, b.l), narrow = Math.min(a.w, b.w);
    return narrow > 0 ? span / narrow : 0;
  }
  function gapY(a, b) { return Math.max(a.t - (b.t + b.h), b.t - (a.t + a.h), 0); }
  function gapX(a, b) { return Math.max(a.l - (b.l + b.w), b.l - (a.l + a.w), 0); }
  // The paragraph block around `bounds` (pure; `pageHeight` is 1 in fractions): the lines the bounds touch (else
  // the nearest within one median height), grown line by line while the gap is at most 1.5 medians and the
  // overlap at least 30 % of the narrower, cut to half the page around the bounds, padded by half a median,
  // united with the bounds.
  function block(lines, bounds, pageHeight) {
    var list = (lines || []).filter(function (c) { return c && c.w > 0 && c.h > 0; });
    if (!list.length || !bounds) { return null; }
    var med = median(list.map(function (c) { return c.h; })), height = pageHeight > 0 ? pageHeight : 1;
    var hit = list.filter(function (c) { return gapY(c, bounds) === 0 && gapX(c, bounds) === 0; });
    if (!hit.length) {
      var nearest = null, best = Infinity;
      list.forEach(function (c) { var gap = Math.max(gapY(c, bounds), gapX(c, bounds)); if (gap < best) { best = gap; nearest = c; } });
      if (!nearest || best >= NEAR_HEIGHTS * med) { return null; }
      hit = [nearest];
    }
    var blk = hit.reduce(union, null), used = hit.slice();
    function grow(above) {
      for (;;) {
        var next = null, nearGap = Infinity;
        list.forEach(function (c) {
          if (used.indexOf(c) !== -1 || (above ? c.t + c.h > blk.t + 1e-9 : c.t < blk.t + blk.h - 1e-9)) { return; }
          var gap = gapY(c, blk);
          if (gap < nearGap && overlapX(c, blk) >= OVERLAP_SHARE) { nearGap = gap; next = c; }
        });
        if (!next || nearGap > BLOCK_GAP * med) { return; }
        used.push(next); blk = union(blk, next);
      }
    }
    grow(true); grow(false);
    var extra = Math.max(0, (BLOCK_SHARE * height - bounds.h) / 2);
    var top = Math.max(blk.t, bounds.t - extra), bottom = Math.min(blk.t + blk.h, bounds.t + bounds.h + extra);
    var pad = PAD_SHARE * med;
    return union(rectOf(blk.l - pad, top - pad, blk.l + blk.w + pad, bottom + pad), rectOf(bounds.l, bounds.t, bounds.l + bounds.w, bounds.t + bounds.h));
  }
  function paragraph(pageNumber, bounds) {
    return lines(pageNumber).then(function (found) { return block(found, bounds, 1); }, function () { return null; });
  }
  // The default region of a box's group: the paragraph, else the margin rule.
  async function regionOf(box) {
    var page = await pageOf(box.page), members = groupOn(box);
    var group = window.hubShapes.groupBounds(members.map(function (b) { return { geometry: geometryOf(b) }; }));
    var region = group ? await paragraph(box.page, group) : null;
    return region || window.hubShapes.regionDefault(members, margin(), page.width, page.height);
  }

  // --- the answer picture ----------------------------------------------

  // The page's zoom in the viewer: its displayed width over its width at scale 1; a page not rendered takes the current scale.
  function zoomOf(page) {
    var view = null, app = window.hubViewer.app(), lib = window.pdfjsLib;
    try { view = window.hubBoxes.pageView(page.number); } catch (error) { view = null; }
    if (view && view.viewport) { return Math.max(view.viewport.width, view.viewport.height) / Math.max(page.width, page.height, 1); }
    var units = lib && lib.PixelsPerInch ? lib.PixelsPerInch.PDF_TO_CSS_UNITS : 96 / 72;
    return (app && app.pdfViewer ? app.pdfViewer.currentScale : 1) * units;
  }
  // One scale for the whole composition: the first page's zoom, lowered so the composition's width fits `width` px,
  // never raised, × dpr at most 2, lowered again so the composition and every part's canvas stay under CANVAS_MAX.
  // `unit` is the page's units per photo pixel (long side / LONGEST); k = pixel × unit is the canvas px per photo pixel.
  function scaleFor(page, composition, parts, pages, width) {
    var unit = Math.max(page.width, page.height, 1) / LONGEST, zoom = zoomOf(page);
    var wide = Math.max(composition.w * unit, 1), css = width > 0 ? Math.min(zoom, width / wide) : zoom;
    var pixel = css * Math.min(window.devicePixelRatio || 1, MAX_DPR);
    pixel = Math.min(pixel, (CANVAS_MAX - 1) / Math.max(composition.w * unit, composition.h * unit, 1));
    parts.forEach(function (p) {
      var pg = pages[p.page], r = p.rect;
      pixel = Math.min(pixel, (CANVAS_MAX - 1) / Math.max(r.w * pg.width, r.h * pg.height, 1));
    });
    return { css: css, pixel: pixel, k: pixel * unit };
  }
  function newest(pageNumber) {
    return allBoxes().filter(function (b) { return b.page === pageNumber; }).map(function (b) { return String(b.updated || ""); }).sort().pop() || "";
  }
  function keyOf(page, rect, scale, extra) {
    return [fileKey(), page.number, rect.l, rect.t, rect.w, rect.h, round4(scale.pixel), newest(page.number), extra || ""].join(":");
  }
  // One unmasked part, rendered once per key and kept for the file's session: a hit moves to the newest end, and past
  // the cap the oldest keys go that are not in `keep` (the keys of the composition being prepared, never released mid-draw).
  function part(page, rect, scale, extra, keep) {
    var key = keyOf(page, rect, scale, extra), hit = partCache.get(key);
    if (hit) { partCache.delete(key); partCache.set(key, hit); return hit; }
    var out = canvas(rect.w * page.width * scale.pixel, rect.h * page.height * scale.pixel);
    var promise = draw(page, rect, scale.pixel, undefined, out).then(function () { return { canvas: out, rect: rect }; });
    promise.catch(function () { release(out); partCache.delete(key); });
    partCache.set(key, promise);
    var old = Array.from(partCache.keys()).filter(function (k) { return !keep || !keep.has(k); });
    old.slice(0, Math.max(0, partCache.size - PARTS_KEPT)).forEach(forget);
    return promise;
  }
  function forget(key) {
    if (key === undefined) { Array.from(partCache.keys()).forEach(forget); return; }
    var kept = partCache.get(key);
    partCache.delete(key);
    if (kept) { kept.then(function (p) { release(p.canvas); }, function () { return null; }); }
  }
  // The size of the page's photo pixels: the long side LONGEST, the composition's unit.
  function sizeOf(page) {
    var long = Math.max(page.width, page.height, 1), s = Math.min(LONGEST / long, (CANVAS_MAX - 1) / long);
    return { w: Math.max(1, Math.round(page.width * s)), h: Math.max(1, Math.round(page.height * s)) };
  }
  // The region of some members on one page: the paragraph around them, else the margin rule.
  async function regionOn(pageNumber, members, page) {
    var group = window.hubShapes.groupBounds(members.map(function (b) { return { geometry: geometryOf(b) }; }));
    var region = group ? await paragraph(pageNumber, group) : null;
    return region || window.hubShapes.regionDefault(members, margin(), page.width, page.height);
  }
  // The first tap: one part per page of the group (its region there), stacked top to bottom in photo pixels with GAP_PX
  // between them, drawn without masks and cached, so the reveal only paints the masks.
  async function prepare(box, options) {
    var opts = options || {}, members = groupAll(box);
    var numbers = members.map(function (b) { return b.page; }).concat([box.page]).filter(function (n, i, all) { return all.indexOf(n) === i; }).sort(function (a, b) { return a - b; });
    var pages = {}, sizes = {};
    (await Promise.all(numbers.map(pageOf))).forEach(function (page) { pages[page.number] = page; sizes[page.number] = sizeOf(page); });
    var found = await Promise.all(numbers.map(async function (n) {
      var on = members.filter(function (b) { return b.page === n; });
      if (!on.length) { on = [box]; }
      return { page: n, rect: await regionOn(n, on, pages[n]), members: on.map(function (b) { return b.id; }) };
    }));
    var y = 0, w = 0, placed = [];
    found.forEach(function (f, i) {
      var size = sizes[f.page], dst = { x: 0, y: y, w: f.rect.w * size.w, h: f.rect.h * size.h };
      placed.push({ part: { page: f.page, key: "p" + f.page, members: f.members, dst: dst, clip: null }, rect: f.rect, page: f.page });
      y += dst.h + (i < found.length - 1 ? GAP_PX : 0); w = Math.max(w, dst.w);
    });
    var composition = { w: Math.max(w, 1), h: Math.max(y, 1), parts: placed.map(function (p) { return p.part; }) };
    var scale = scaleFor(pages[numbers[0]], composition, placed, pages, Number(opts.width) || 0);
    var keep = new Set(placed.map(function (p) { return keyOf(pages[p.page], p.rect, scale, p.part.key); }));
    var parts = await Promise.all(placed.map(function (p) {
      return part(pages[p.page], p.rect, scale, p.part.key, keep).then(function (made) { return { canvas: made.canvas, rect: p.rect, part: p.part }; });
    }));
    return { page: pages[numbers[0]], members: members, composition: composition, parts: parts, scale: scale, pages: pages };
  }
  // A polygon's signed area in page fractions (y down): negative means its points run the other way round.
  function signedArea(points) {
    return points.reduce(function (sum, p, i) { var q = points[(i + 1) % points.length]; return sum + p[0] * q[1] - q[0] * p[1]; }, 0) / 2;
  }
  // One outline as a subpath in page fractions, walked in one direction (rectangles and ellipses clockwise, a polygon's
  // points reversed when its signed area is negative), so under non-zero winding overlapping outlines unite.
  function outline(context, box) {
    var g = geometryOf(box), b = boundsOf(box);
    if (Array.isArray(g.points)) {
      var points = signedArea(g.points) < 0 ? g.points.slice().reverse() : g.points;
      points.forEach(function (p, i) { if (i) { context.lineTo(p[0], p[1]); } else { context.moveTo(p[0], p[1]); } });
      context.closePath();
    } else if (box.shape === "ellipse") {
      context.moveTo(b.l + b.w, b.t + b.h / 2);
      context.ellipse(b.l + b.w / 2, b.t + b.h / 2, b.w / 2, b.h / 2, 0, 0, Math.PI * 2);
    } else {
      context.rect(b.l, b.t, b.w, b.h);
    }
  }
  function shapePath(context, box) { context.beginPath(); outline(context, box); }
  // The masks as the page stands now: every hidden or asked box outside the opened group (the opened group
  // counted revealed); a mask without holes is filled on
  // the answer canvas, a mask with holes (hubBoxOrder.holesOf) on a canvas of its own bounds, its holes erased with
  // destination-out, then drawn on and released at once (a mobile browser's canvas budget never holds one canvas per mask).
  // `brush` is what answer sets per part before the call: `at`, where the rect's top-left lands on the canvas; `hue`
  // (masked true), the opened group's colour function, so its own boxes are painted as the page's hidden boxes are and
  // count as the page says.
  var brush = { at: { x: 0, y: 0 }, hue: null };
  function paintMasks(context, rect, page, scale, opened) {
    var W = page.width * scale, H = page.height * scale, states = window.hubBoxes.stateOf, order = window.hubBoxOrder;
    var ox = brush.at.x - rect.l * W, oy = brush.at.y - rect.t * H;
    var onPage = allBoxes().filter(function (b) { return b.page === page.number; });
    function inGroup(b) { return opened.indexOf(b.id) !== -1 && !brush.hue; }
    function shownState(id) { return !brush.hue && opened.indexOf(Number(id)) !== -1 ? "revealed" : states(id); }
    function skipped(b) {
      if (inGroup(b)) { return true; }
      if (brush.hue && opened.indexOf(b.id) !== -1) { return false; }   // masked true: every opened member in its hue, whatever its state
      return shownState(b.id) === "revealed";
    }
    function colourOf(b) { return brush.hue && opened.indexOf(b.id) !== -1 ? brush.hue(b) : MASK; }
    function holed(b, holes) {
      var bb = boundsOf(b), w = clamp(Math.ceil(bb.w * W), 1, CANVAS_MAX), h = clamp(Math.ceil(bb.h * H), 1, CANVAS_MAX);
      var made = canvas(w, h), own = made.getContext("2d"), sx = w / (bb.w || 1), sy = h / (bb.h || 1);
      own.clearRect(0, 0, w, h);
      own.setTransform(sx, 0, 0, sy, -bb.l * sx, -bb.t * sy);       // the page's fractions onto the mask's canvas
      own.fillStyle = colourOf(b);
      shapePath(own, b);
      own.fill();
      own.globalCompositeOperation = "destination-out";
      holes.forEach(function (hole) { shapePath(own, hole); own.fill(); });
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.drawImage(made, bb.l * W + ox, bb.t * H + oy, bb.w * W, bb.h * H);
      release(made);
    }
    onPage.forEach(function (b) {
      if (skipped(b)) { return; }
      var holes = order.holesOf(b, onPage, shownState);
      if (holes.length) { holed(b, holes); return; }
      context.setTransform(W, 0, 0, H, ox, oy);
      context.fillStyle = colourOf(b);
      shapePath(context, b);
      context.fill();
    });
    context.setTransform(1, 0, 0, 1, 0, 0);
  }
  // The hue of a group's masks (masked true): hubShapes.colours' index on the page into HUES (pemacs-boxes.css's eight).
  function hueOf(all) {
    var map = window.hubShapes.colours(all) || {};
    return function (b) { var index = (map[b.page] || {})[b.number] || 1; return HUES[(index - 1) % HUES.length]; };
  }
  // The reveal: one fresh canvas of the composition (displayed width the composition's width at the group's scale), each part
  // clipped to its members' outlines, the masks painted now; `region` and `place` for the chart key.
  async function answer(box, options) {
    var opts = options || {}, made = await prepare(box, options), k = made.scale.k, c = made.composition, masked = opts.masked;
    var out = canvas(c.w * k, c.h * k), context = out.getContext("2d"), opened = made.members.map(function (b) { return b.id; });
    var hue = masked === true ? hueOf(allBoxes()) : null, holder = null;
    var ratio = made.scale.pixel > 0 ? made.scale.css / made.scale.pixel : 1;
    made.parts.forEach(function (p) {
      var dst = p.part.dst, rect = p.rect, page = made.pages[p.part.page], at = { x: dst.x * k, y: dst.y * k };
      var scale = dst.w * k / Math.max(rect.w * page.width, 1e-9);     // canvas px per page unit of this part
      context.save();
      context.beginPath(); context.rect(at.x, at.y, dst.w * k, dst.h * k); context.clip();   // the part's own place, every view
      if (p.part.clip && p.part.clip.length) {                         // crop: cut again by the outlines (the intersection)
        context.setTransform(page.width * scale, 0, 0, page.height * scale, at.x - rect.l * page.width * scale, at.y - rect.t * page.height * scale);
        context.beginPath();
        p.part.clip.forEach(function (id) { var member = byId(id); if (member) { outline(context, member); } });
        context.setTransform(1, 0, 0, 1, 0, 0);
        context.clip();
      }
      context.drawImage(p.canvas, at.x, at.y, dst.w * k, dst.h * k);
      brush.at = at; brush.hue = hue;
      if (masked !== false) { paintMasks(context, rect, page, scale, opened); }
      context.restore();
      if (!holder && p.part.page === box.page && p.part.members.indexOf(box.id) !== -1) { holder = p; }
    });
    out.style.width = round4(c.w * k * ratio) + "px";
    out.setAttribute("data-hub-composition", JSON.stringify({ w: c.w, h: c.h }));
    out.region = holder ? { l: holder.rect.l, t: holder.rect.t, w: holder.rect.w, h: holder.rect.h } : null;
    out.place = holder ? { x: round4(holder.part.dst.x * k * ratio), y: round4(holder.part.dst.y * k * ratio),
      w: round4(holder.part.dst.w * k * ratio), h: round4(holder.part.dst.h * k * ratio) } : null;
    return out;
  }

  // --- the page's text and where a term stands on it ------------------------------------------------------------
  async function text(pageNumber) {
    var page = await pageOf(pageNumber), content = await page.pdfPage.getTextContent(), out = "";
    (content.items || []).forEach(function (item) {
      if (typeof item.str === "string") { out += item.str; }
      if (item.hasEOL) { out += "\n"; }
    });
    return out.split("\n").map(function (line) { return line.replace(/[ \t\u00a0]+/g, " ").trim(); }).join("\n").replace(/\n{3,}/g, "\n\n").trim();
  }
  var WORD = /[A-Za-z0-9\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff]/;
  // The page's characters line by line: each glyph's letters share its width; a gap between two glyphs is one space.
  function charLines(found) {
    var sorted = found.slice().sort(function (a, b) { return a.rect.t - b.rect.t || a.rect.l - b.rect.l; }), rows = [];
    sorted.forEach(function (g) {
      var mid = g.rect.t + g.rect.h / 2, row = rows.filter(function (r) { return Math.abs(r.mid - mid) < r.h / 2; })[0];
      if (!row) { row = { mid: mid, h: g.rect.h, items: [] }; rows.push(row); }
      row.items.push(g);
    });
    return rows.map(function (row) {
      var chars = [];
      row.items.sort(function (a, b) { return a.rect.l - b.rect.l; }).forEach(function (g, i) {
        var s = g.str, n = s.length, last = chars[chars.length - 1];
        if (i && last && last.c !== " ") { chars.push({ c: " ", r: null }); }
        for (var k = 0; k < n; k += 1) {
          var c = /\s/.test(s.charAt(k)) ? " " : s.charAt(k).toLowerCase();
          if (c === " " && chars.length && chars[chars.length - 1].c === " ") { continue; }
          chars.push({ c: c, r: { l: g.rect.l + g.rect.w * k / n, t: g.rect.t, w: g.rect.w / n, h: g.rect.h } });
        }
      });
      return chars;
    });
  }
  async function find(pageNumber, term) {
    var want = String(term || "").toLowerCase().replace(/\s+/g, " ").trim(), page, content, found = [];
    if (!want) { return []; }
    page = await pageOf(pageNumber); content = await page.pdfPage.getTextContent();
    charLines(glyphs(page, content)).forEach(function (chars) {
      var line = chars.map(function (c) { return c.c; }).join(""), at = line.indexOf(want);
      while (at !== -1) {
        var end = at + want.length, before = at > 0 ? line.charAt(at - 1) : " ", after = end < line.length ? line.charAt(end) : " ";
        if (!WORD.test(before) && !WORD.test(after)) {
          var box = null;
          chars.slice(at, end).forEach(function (c) { if (c.r) { box = union(box, rectOf(c.r.l, c.r.t, c.r.l + c.r.w, c.r.t + c.r.h)); } });
          if (box) {
            var pad = box.h * 0.1, made = rectOf(box.l - pad, box.t - pad, box.l + box.w + pad, box.t + box.h + pad);
            if (made.w >= 0.005 && made.h >= 0.005) { found.push(made); }
          }
        }
        at = line.indexOf(want, at + 1);
      }
    });
    return found;
  }

  window.hubRegion = Object.freeze({ pageOf: pageOf, render: render, pagePicture: pagePicture, lines: lines,
    block: block, paragraph: paragraph, regionOf: regionOf, prepare: prepare, answer: answer, forget: forget,
    text: text, find: find });
}());
