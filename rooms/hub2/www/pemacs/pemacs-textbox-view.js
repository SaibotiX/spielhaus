// rooms/hub2/www/pemacs/pemacs-textbox-view.js — how a question box looks on the page: its display height, the read-only
// bands, the grip that makes a revealed box taller for now, the one save of a taller height when selected in edit mode.
// The bands are plain text.
// API: window.hubTextBoxView (frozen): need(box, dims) -> the page fraction the question needs (band, two lines, chrome);
//   size(element, box, li) (height max(stored, need), or the held height of a revealed box; in edit mode a selected box shown
//   taller than stored saves that height once per box per visit through hubBoxes.editFields, one MutationObserver per
//   primary layer; the grip on a revealed box of a study layer); band(q, a, box, li) (the question and answer as text);
//   enlarged(id) -> the held fraction | null; reset(id).
// The grip div.hub-textbox-grip (role separator): a drag on a fine pointer, a tap (two lines) on a coarse one; nothing saved;
// dropped when the box leaves "revealed". Reads hubBoxes, hubTextLayout, hubShapes. Style-property writes only (the height). ES2017.

(function () {
  "use strict";

  var GRIP_LABEL = "Make the box taller for now", COARSE = "(pointer: coarse)", TAP_LINES = 2;
  var held = {};        // box id → the enlarged height (a page fraction) while a revealed box is held taller
  var posted = {};      // box id → true once this visit posted the display height (one resize step per box)
  var watchers = {};    // box id → the MutationObserver on the enlarged element's class
  var layers = new WeakSet();   // the primary layers whose selection is watched (watchSelection)

  function host() { return window.hubBoxes || null; }
  function engine() { return window.hubTextLayout || null; }
  function shapes() { return window.hubShapes; }
  function coarse() { return window.matchMedia(COARSE).matches; }
  function round4(x) { return Math.round(Number(x) * 10000) / 10000; }
  function stringOf(value) { return value === null || value === undefined ? "" : String(value); }
  function empty(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }
  function lineFraction(dims) { var e = engine(); return e && dims ? (e.FONT_PX * e.LINE) / dims.pageHeight : 0.02; }
  function tolerance(dims) { return lineFraction(dims) / 10; }    // a tenth of a line: smaller differences post nothing
  function boxById(id) { var h = host(); return h ? h.boxes().filter(function (b) { return b.id === Number(id); })[0] || null : null; }
  function elementsOf(id) { return document.querySelectorAll('.hub-boxes > .hub-box[data-hub-box="' + Number(id) + '"]'); }

  // --- the display height --------------------------------------------------------------------------------
  function need(box, dims) {
    var e = engine(), g, widthPx, m, px;
    if (!e || !box || !dims || !shapes()) { return 0; }
    g = shapes().bounds(box.geometry); widthPx = g.w * dims.pageWidth;
    m = e.measure(stringOf(box.question), "", widthPx);
    px = m.bandPx + e.PAD_PX + 2 * m.linePx;
    return round4(px / dims.pageHeight);
  }
  function display(box, dims) { return Math.max(shapes().bounds(box.geometry).h, need(box, dims)); }
  function revealed(id) { var h = host(); return !!h && h.stateOf(id) === "revealed"; }
  function size(element, box, li) {
    var dims = li ? li.dims : null, g, needed, shown, id;
    if (!element || !box || !engine() || !dims || !shapes()) { return; }
    id = box.id; g = shapes().bounds(box.geometry); needed = need(box, dims); shown = Math.max(g.h, needed);
    if (held[id] !== undefined && revealed(id)) { shown = Math.max(shown, held[id]); watch(element, id); } else { delete held[id]; }
    element.style.height = (shown * 100) + "%";
    taller(element, box, li, g, needed); watchSelection(li);
    grip(element, box, li);
  }
  // a box shown taller than stored posts that height once per visit when it is selected in edit mode on the
  // primary layer; a refusal is said and the next selection tries again.
  function taller(element, box, li, g, needed) {
    var h = host(), dims = li.dims, id = box.id;
    if (h && li.primary && h.mode() === "edit" && element.classList.contains("hub-box-selected") && needed - g.h > tolerance(dims) && !posted[id]) {
      posted[id] = true;
      Promise.resolve(h.editFields(id, { geometry: { l: g.l, t: g.t, w: g.w, h: Math.min(needed, round4(1 - g.t)) } })).then(null, function (why) {
        delete posted[id];
        h.say(String(why && why.message ? why.message : why || "Not saved; try again."), "refused");
      });
    }
  }
  // A selection only toggles hub-box-selected (pemacs-boxedit.js's paint redraws nothing), so one observer per primary
  // layer in edit mode runs the check when a question box becomes selected.
  function watchSelection(li) {
    var h = host();
    if (!h || !li || !li.primary || !li.element || h.mode() !== "edit" || layers.has(li.element)) { return; }
    layers.add(li.element);
    new MutationObserver(function (records) {
      records.forEach(function (record) {
        var el = record.target, box = el.classList.contains("hub-box-selected") ? boxById(el.getAttribute("data-hub-box")) : null;
        var info = box && box.kind === "text" ? h.layerInfo(box.page) : null;
        if (info && info.element === li.element && info.dims && shapes() && engine()) {
          taller(el, box, info, shapes().bounds(box.geometry), need(box, info.dims));
        }
      });
    }).observe(li.element, { attributes: true, attributeFilter: ["class"], subtree: true });
  }

  // --- the band in a read-only state ---------------------------------------------------------------------
  function fill(target, text) {
    if (!target) { return; }
    empty(target);
    target.appendChild(document.createTextNode(stringOf(text)));
  }
  function band(q, a, box) {
    if (!box) { return false; }
    fill(q, box.question); fill(a, box.answer);
    return true;
  }

  // --- the temporary enlargement: a grip on a revealed box of a study layer; nothing posted ---------------
  function hold(element, box, li, fraction) {
    var g = shapes().bounds(box.geometry), floor = display(box, li.dims), top = round4(1 - g.t);
    var h = Math.min(Math.max(fraction, floor), Math.max(floor, top));
    held[box.id] = round4(h); element.style.height = (h * 100) + "%"; watch(element, box.id);
  }
  function watch(element, id) {   // one observer per enlarged element: the size is dropped when hub-box-revealed leaves
    if (watchers[id] && watchers[id].element === element) { return; }
    if (watchers[id]) { watchers[id].observer.disconnect(); }
    var observer = new MutationObserver(function () { if (!element.classList.contains("hub-box-revealed")) { reset(id); } });
    observer.observe(element, { attributes: true, attributeFilter: ["class"] });
    watchers[id] = { element: element, observer: observer };
  }
  function reset(id) {
    var box = boxById(id), h = host(), li = box && h ? h.layerInfo(box.page) : null, i, list;
    delete held[id];
    if (watchers[id]) { watchers[id].observer.disconnect(); delete watchers[id]; }
    if (!box || !li || !li.dims || !shapes()) { return; }
    list = elementsOf(id);
    for (i = 0; i < list.length; i += 1) { list[i].style.height = (display(box, li.dims) * 100) + "%"; }
  }
  function enlarged(id) { return held[id] !== undefined ? held[id] : null; }
  function wireGrip(g, element, box, li) {
    var drag = null;
    g.addEventListener("pointerdown", function (event) {
      event.stopPropagation();                      // never the layer's tap or the editor's move
      if (coarse()) { return; }                     // the phone taps (a drag is for a mouse)
      event.preventDefault();
      var start = held[box.id] !== undefined ? held[box.id] : display(box, li.dims), px = element.getBoundingClientRect().height;
      drag = { y: event.clientY, start: start, perPx: px > 0 && start > 0 ? start / px : 0 };
      if (typeof g.setPointerCapture === "function") { try { g.setPointerCapture(event.pointerId); } catch (error) { /* no capture: the move still arrives while over the grip */ } }
    });
    g.addEventListener("pointermove", function (event) {
      if (!drag || !drag.perPx) { return; }
      event.stopPropagation(); hold(element, box, li, drag.start + (event.clientY - drag.y) * drag.perPx);
    });
    function end(event) { if (drag) { event.stopPropagation(); } drag = null; }
    g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
    g.addEventListener("click", function (event) {
      event.stopPropagation(); event.preventDefault();     // a tap on the grip never hides the box
      if (!coarse()) { return; }
      hold(element, box, li, (held[box.id] !== undefined ? held[box.id] : display(box, li.dims)) + TAP_LINES * lineFraction(li.dims));
    });
  }
  function grip(element, box, li) {
    var old = element.querySelector(":scope > .hub-textbox-grip"), g;
    var studying = !!li && !!li.element && !li.element.classList.contains("hub-boxes-editing");
    if (!studying || !element.classList.contains("hub-box-revealed") || !li.dims) { if (old) { old.remove(); } return; }
    if (old) { return; }
    g = document.createElement("div");
    g.className = "hub-textbox-grip"; g.setAttribute("role", "separator"); g.setAttribute("aria-label", GRIP_LABEL);
    wireGrip(g, element, box, li);
    element.appendChild(g);
  }

  window.hubTextBoxView = Object.freeze({ need: need, size: size, band: band, enlarged: enlarged, reset: reset });
}());
