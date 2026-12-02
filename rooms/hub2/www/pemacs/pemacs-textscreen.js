// rooms/hub2/www/pemacs/pemacs-textscreen.js — Keyboard mode's screen keys, the line centred, where the cursor starts, the cursor following a scroll, a new shape and a click.
// O opens the Settings window.
// The band is the visible part of #viewerContainer. V / Shift+V (keyboard.screen_next / screen_previous) scroll 0.85 of
// the band and put the point on the first (last) line wholly in the new band that was not in the old one; at the file's
// ends the status line says so. L / Ctrl+L (keyboard.recenter) put the cursor's line in the middle, then the top, then
// the bottom (within a second). The start: the selected box's top-left word when it lies in the band, else the last
// place, else the first whole line of the band. The follow: 200 ms after the last scroll a cursor outside the band goes
// to the first (last) whole line; never while a shape is held or within 300 ms of this script's own scrolls. A new
// shape (hubBoxes.onBoxCreated) takes the point under its top-left corner unless a mark stands or the Edit Mode posts.
// A primary-button click (mouse, within 6 px) on text under no box puts the point on the clicked word.
// keyboard.options runs settings.open; Esc (the cursor's keyboard.leave) closes that window first (closeOptions).
// API window.hubTextScreen (frozen): screen(direction), recenter(), band(), firstInBand(direction), startAt(last, box),
// toBox(box), wordAt(page, x, y), closeOptions().
// Reads hubTextCursor, hubBoxes (boxes, editor, layerOf, onBoxCreated; tool when present), hubShapes, hubBoxHit.boxesAt,
// hubTextShape (held, busy), hubKeys, hubFrame (isOpen, close), hubViewer.say. Listeners on #viewerContainer only;
// posts nothing; stores nothing. ES2017.

(function () {
  "use strict";

  if (!window.hubViewer || !window.hubKeys) { return; }

  var FIRST = "First word of the file.", LAST = "Last word of the file.";
  var SCREEN = 0.85, CYCLE_MS = 1000, QUIET_MS = 200, OWN_MS = 300, TAP_PX = 6;
  var st = { ownAt: 0, timer: null, seenTop: 0, cycleAt: 0, cycle: 0, press: null, opened: false };

  function cursor() { return window.hubTextCursor || null; }
  function host() { return window.hubBoxes || null; }
  function on() { var c = cursor(); return !!c && c.isOn(); }
  function container() { return document.getElementById("viewerContainer"); }
  function say(text) { window.hubViewer.say(text, ""); }
  function at(page, line, word) { return { page: page, line: line, word: word }; }
  function geometryOf(box) { return typeof box.geometry === "string" ? JSON.parse(box.geometry) : box.geometry; }
  function shapeOf(box) { return Object.assign({}, box, { geometry: geometryOf(box) }); }
  function held() { return !!window.hubTextShape && !!window.hubTextShape.held(); }
  function busy() { return !!window.hubTextShape && window.hubTextShape.busy(); }
  function usable(line) { return !!line && line.words.length > 0 && line.skip !== true; }
  function own() { st.ownAt = Date.now(); }     // the follow passes over the scrolls of the next 300 ms

  // --- the band and the lines in it ---------------------------------------------------------------------
  function band() {
    var c = container(), r = c ? c.getBoundingClientRect() : null;
    return r ? { top: r.top, bottom: r.top + c.clientHeight } : { top: 0, bottom: 0 };
  }
  function pageEl(page) { var c = container(); return c ? c.querySelector('.page[data-page-number="' + Number(page) + '"]') : null; }
  function pageRect(page) {   // the page's drawn area (the box rectOf measures in)
    var el = pageEl(page), wrapper = el ? el.querySelector(".canvasWrapper") || el : null;
    return wrapper ? wrapper.getBoundingClientRect() : null;
  }
  function clientOf(page, r) {   // fractions of the page → client pixels, top and bottom
    var p = r ? pageRect(page) : null;
    return p ? { top: p.top + r.t * p.height, bottom: p.top + (r.t + r.h) * p.height } : null;
  }
  function lineFractions(model, line) { var t = 1 - line.top / model.height; return { t: t, h: (line.top - line.bottom) / model.height }; }
  function readingOrder(model) {   // the entries' indexes, rows then segments
    return model.lines.map(function (line, i) { return i; }).sort(function (a, b) {
      var x = model.lines[a], y = model.lines[b];
      return ((x.row || 0) - (y.row || 0)) || ((x.segment || 0) - (y.segment || 0)) || (a - b);
    });
  }
  function bandPages() {   // the pages whose elements meet the band, in order
    var c = container(), b = band(), out = [];
    if (!c) { return out; }
    Array.prototype.forEach.call(c.querySelectorAll(".page[data-page-number]"), function (el) {
      var r = el.getBoundingClientRect();
      if (r.bottom > b.top && r.top < b.bottom) { out.push(Number(el.getAttribute("data-page-number"))); }
    });
    return out.sort(function (a, b2) { return a - b2; });
  }
  // The lines wholly in the band in reading order, [{page, line}], their models loaded on demand.
  function whole() {
    var pages = bandPages(), c = cursor();
    if (!c || !pages.length) { return Promise.resolve([]); }
    return Promise.all(pages.map(function (page) { return c.modelOf(page).then(null, function () { return null; }); })).then(function (models) {
      var b = band(), out = [];
      models.forEach(function (model, k) {
        if (!model || !model.height) { return; }
        readingOrder(model).forEach(function (i) {
          var line = model.lines[i], r = usable(line) ? clientOf(pages[k], lineFractions(model, line)) : null;
          if (r && r.top >= b.top && r.bottom <= b.bottom) { out.push({ page: pages[k], line: i }); }
        });
      });
      return out;
    });
  }
  function keyOf(entry) { return entry.page + ":" + entry.line; }
  // The first word of the first (direction 1) or the last (-1) whole line of the band; `pass`, a set of page:line
  // keys, names lines passed over (V's lines wholly in the band before its scroll). Null when there is none.
  function firstInBand(direction, pass) {
    return whole().then(function (list) {
      var left = pass ? list.filter(function (entry) { return !pass.has(keyOf(entry)); }) : list;
      var pick = direction < 0 ? left[left.length - 1] : left[0];
      return pick ? at(pick.page, pick.line, 0) : null;
    });
  }
  function inBand(position) {   // the word's rectangle wholly in the band (its page's model loaded first)
    var c = cursor();
    if (!c || !position) { return Promise.resolve(false); }
    return c.modelOf(position.page).then(function (model) {
      if (!usable(model.lines[position.line])) { return false; }
      var r = clientOf(position.page, c.rectOf(position)), b = band();
      return !!r && r.top >= b.top && r.bottom <= b.bottom;
    }, function () { return false; });
  }

  // --- V and Shift+V -----------------------------------------------------------------------------------
  function screen(direction) {
    var c = container(), tc = cursor(), d = direction < 0 ? -1 : 1;
    if (!on() || !c) { return Promise.resolve(false); }
    var stuck = d > 0 ? c.scrollTop >= c.scrollHeight - c.clientHeight - 1 : c.scrollTop <= 0;
    if (stuck) {      // the view cannot move: the last (first) whole line, then the file's end said
      return firstInBand(-d).then(function (pos) {
        var p = tc.position();
        if (!pos || !on()) { return true; }
        if (p && p.page === pos.page && p.line === pos.line) { say(d > 0 ? LAST : FIRST); return true; }
        own();
        return tc.place(pos, false).then(function () { return true; });
      });
    }
    return whole().then(function (list) {
      var before = new Set(list.map(keyOf));
      own();
      c.scrollTo({ top: c.scrollTop + d * SCREEN * c.clientHeight, behavior: "instant" });
      return firstInBand(d, before).then(function (pos) { return pos || firstInBand(d); });
    }).then(function (pos) {
      if (!pos || !on()) { return true; }     // a band without a whole line: the point stays, nothing said
      return tc.place(pos, false).then(function () { return true; });
    });
  }

  // --- L and Ctrl+L: middle, top within a second, bottom, middle -------------------------------------------
  function recenter() {
    var tc = cursor(), c = container(), p = on() ? tc.position() : null;
    if (!p || !c) { return false; }
    var now = Date.now(), r = clientOf(p.page, tc.rectOf(p)), b = band(), delta;
    st.cycle = now - st.cycleAt < CYCLE_MS ? (st.cycle + 1) % 3 : 0;
    st.cycleAt = now;
    if (!r) { return true; }
    if (st.cycle === 1) { delta = r.top - b.top; } else if (st.cycle === 2) { delta = r.bottom - b.bottom; } else { delta = (r.top + r.bottom) / 2 - (b.top + b.bottom) / 2; }
    own();
    c.scrollTop = c.scrollTop + delta;
    return true;
  }

  // --- the follow ---------------------------------------------------------------------------------------
  function onScroll() {
    if (st.timer) { window.clearTimeout(st.timer); }
    st.timer = window.setTimeout(follow, QUIET_MS);
  }
  function follow() {
    var c = container(), tc = cursor(), top = c ? c.scrollTop : 0, before = st.seenTop, p, r, b, down;
    st.timer = null;
    st.seenTop = top;      // remembered each time, an ignored scroll too
    if (!c || !on() || held() || Date.now() - st.ownAt < OWN_MS) { return; }
    p = tc.position(); r = p ? clientOf(p.page, tc.rectOf(p)) : null; b = band();
    if (!r || (r.bottom > b.top && r.top < b.bottom)) { return; }     // in the band, or partly
    down = top > before || (top === before && r.bottom <= b.top);     // the view went down (no change seen: the side it left by)
    firstInBand(down ? 1 : -1).then(function (pos) { if (pos && on() && !held()) { tc.place(pos, false); } });
  }

  // --- the word under a point, the start, a new shape ------------------------------------------------
  // A click (`nearest`): the word whose rectangle holds (x, y) (fractions of the unrotated page), else on the line
  // whose band [top - 0.25 h, top + 1.25 h] holds y the word nearest x. A shape's corner (wordAt): its top-left word,
  // the first word not left of x on the first line whose middle lies at or below y within [top - 1.25 h, top + 1.25 h]
  // (the shape reaches down from its corner, and a drawn box stands a padding above its words; the word rectangles
  // are taller than the lines, so an exact hit could name the line above). Where several lines' bands hold y, a
  // click takes the line whose middle is nearest; lines alike in that (the segments of one row) go by the word
  // nearest x. Null when no line's band holds y.
  function rank(f, y, nearest) { var mid = f.t + f.h / 2; return nearest ? Math.abs(y - mid) : (mid >= y ? mid - y : 10 + y - mid); }
  function find(page, x, y, nearest) {
    var tc = cursor();
    if (!tc) { return Promise.resolve(null); }
    return tc.modelOf(page).then(function (model) {
      var best = null, bestRank = Infinity, bestGap = Infinity, found = null;
      readingOrder(model).forEach(function (i) {
        var line = model.lines[i], f = usable(line) && model.height ? lineFractions(model, line) : null, rects, gap, rk, first;
        if (found || !f || y < f.t - (nearest ? 0.25 : 1.25) * f.h || y > f.t + 1.25 * f.h) { return; }
        rects = line.words.map(function (word, w) { return tc.rectOf(at(page, i, w)); });
        if (nearest) { rects.forEach(function (r, w) { if (!found && r && x >= r.l && x <= r.l + r.w && y >= r.t && y <= r.t + r.h) { found = at(page, i, w); } }); }
        rk = rank(f, y, nearest);
        if (rk > bestRank + 1e-9) { return; }
        if (rk < bestRank - 1e-9) { bestRank = rk; bestGap = Infinity; }
        first = rects.findIndex(function (r) { return !!r && r.l + r.w >= x; });   // a corner: the first word not left of it
        rects.forEach(function (r, w) {
          gap = r ? Math.max(0, r.l - x, x - (r.l + r.w)) : Infinity;
          if (gap < bestGap) { bestGap = gap; best = at(page, i, nearest || first === -1 ? w : first); }
        });
      });
      return found || best;
    }, function () { return null; });
  }
  function wordAt(page, x, y) { return find(Number(page), x, y, false); }
  function cornerOf(box) { var b = window.hubShapes.bounds(geometryOf(box)); return { l: b.l, t: b.t }; }
  function startAt(last, box) {
    var corner = box && box.geometry ? cornerOf(box) : null;
    var first = corner ? wordAt(box.page, corner.l, corner.t) : Promise.resolve(null);
    return first.then(function (pos) { return inBand(pos).then(function (ok) { return ok ? pos : null; }); }).then(function (pos) {
      if (pos) { return pos; }
      return inBand(last).then(function (ok) { return ok ? at(last.page, last.line, last.word) : firstInBand(1); });
    });
  }
  function toBox(box) {
    var tc = cursor(), corner;
    if (!on() || !box || !box.geometry) { return Promise.resolve(false); }
    own();
    corner = cornerOf(box);
    return wordAt(box.page, corner.l, corner.t).then(function (pos) {
      if (!pos || !on()) { return true; }
      return tc.place(pos, false).then(function () { return true; });
    });
  }
  function inside(box, position) {   // the centre of the cursor's word inside the shape
    var r = Number(box.page) === position.page ? cursor().rectOf(position) : null;
    return !!r && window.hubShapes.contains(shapeOf(box), r.l + r.w / 2, r.t + r.h / 2, 0);
  }
  function fresh(box) {   // a new shape takes the point, unless a mark stands, the Edit Mode posts, or already inside
    var tc = cursor(), p;
    if (!box || !on() || tc.mark() || busy()) { return; }
    p = tc.position();
    if (p && inside(box, p)) { return; }
    toBox(box);
  }
  function created(box) { try { fresh(box); } catch (error) { /* the host's other listeners run */ } }
  function moved() {
    try { own(); } catch (error) { /* the cursor's setPoint goes on */ }
  }

  // --- a click on the text: never prevented, the editor's own tap still clears its selection --------
  function pageOf(target) { var el = target && target.closest ? target.closest(".page[data-page-number]") : null; return el ? Number(el.getAttribute("data-page-number")) : 0; }
  function clickable(event) {
    var h = host(), editor = h ? h.editor() : null, page = pageOf(event.target), layer, point, boxes, tool;
    if (!on() || !h || event.button !== 0 || event.pointerType !== "mouse" || !page) { return 0; }
    tool = typeof h.tool === "function" ? h.tool() : "";
    if (tool === "text" || tool === "polygon" || (editor && editor.isDrawing())) { return 0; }
    if (event.target.closest(".hub-box")) { return 0; }
    layer = h.layerOf(page);
    if (!layer || !window.hubBoxHit) { return 0; }
    point = window.hubShapes.pointer(layer, event.clientX, event.clientY, 0);
    boxes = h.boxes().filter(function (b) { return Number(b.page) === page; }).map(shapeOf);
    return window.hubBoxHit.boxesAt({ layer: layer, point: point, boxes: boxes }).length ? 0 : page;
  }
  function onPress(event) {
    try { var page = clickable(event); st.press = page ? { x: event.clientX, y: event.clientY, page: page } : null; } catch (error) { st.press = null; }
  }
  function onRelease(event) {
    var press = st.press, layer, point;
    st.press = null;
    if (!press || !on() || event.button !== 0 || Math.hypot(event.clientX - press.x, event.clientY - press.y) >= TAP_PX) { return; }
    layer = host().layerOf(press.page);
    if (!layer) { return; }
    point = window.hubShapes.pointer(layer, event.clientX, event.clientY, 0);
    find(press.page, point[0], point[1], true).then(function (pos) { if (pos && on()) { cursor().place(pos, false); } });
  }

  // --- O: the Settings window ----------------------------------------------------------------------------------
  function openOptions() {
    if (!on()) { return false; }
    st.opened = window.hubKeys.run("settings.open") !== false;
    return true;
  }
  function closeOptions() {   // the cursor's keyboard.leave asks first: Esc closes what O opened while it is open
    if (st.opened && window.hubFrame && window.hubFrame.isOpen("settings")) {
      window.hubFrame.close("settings");
      st.opened = false;
      return true;
    }
    st.opened = false;
    return false;
  }

  // --- the keys, the hooks and the listeners (each added once) ----------------------------------------------------
  window.hubKeys.on("keyboard.screen_next", function () { if (!on()) { return false; } screen(1); return true; });
  window.hubKeys.on("keyboard.screen_previous", function () { if (!on()) { return false; } screen(-1); return true; });
  window.hubKeys.on("keyboard.recenter", recenter);
  window.hubKeys.on("keyboard.options", openOptions);
  function listen() {     // viewer.html loads this in its head: #viewerContainer exists at DOMContentLoaded only
    var c = container();
    if (host() && typeof host().onBoxCreated === "function") { host().onBoxCreated(created); }
    if (cursor()) { cursor().onMove(moved); }
    if (!c) { return; }
    st.seenTop = c.scrollTop;
    c.addEventListener("scroll", onScroll, { passive: true });
    c.addEventListener("pointerdown", onPress, true);
    c.addEventListener("pointerup", onRelease, true);
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", listen, { once: true }); } else { listen(); }

  window.hubTextScreen = Object.freeze({
    screen: screen, recenter: recenter, band: band, firstInBand: firstInBand, startAt: startAt, toBox: toBox,
    wordAt: wordAt, closeOptions: closeOptions
  });
}());
