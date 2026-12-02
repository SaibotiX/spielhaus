// rooms/hub2/www/pemacs/pemacs-chart-pick.js — marking a chart on the page by clicks, for the Chart window.
// Short click prompts; the host's tool() read only when present.
// start(kind, box, values, onDone(frame), onCancel) -> bool: the points in order (pie: centre, rim, start; bars: zero,
// the known value's point, the first and the last bar's middle; lines: the first and the last category on the x axis,
// then the two gridlines), each asked on the status line with a Cancel button (hubBoxes.say(text, "", [button])).
// values: {known: {text, value}, grid: [{text, value}, {text, value}], series}. The last point calls onDone(frame).
// cancel() -> bool; active() -> bool. The clicks: capturing pointer listeners on the page view's element (the box
// layer's parent) for the pick's life, each stopping propagation; a point is placed on a single pointer's lift within
// MOVE_PX of its press, through hubShapes.pointer on the live layer at its rotation (hubBoxes.layerInfo), 4 decimals.
// While picking the host's tool leaves "text" (setTool("rect")) and comes back after the click that follows the last
// lift (or RESTORE_MS). A press after the host left edit mode cancels.
// API window.hubChartPick (frozen): start, cancel, active.
// Reads hubBoxes (layerOf, layerInfo, mode, say, setTool; tool when present), hubShapes (pointer, round4). Posts
// nothing; stores nothing; no key listener. createElement and textContent only; ES2017.

(function () {
  "use strict";

  var MOVE_PX = 10;                 // a lift farther than this from its press is a drag or a scroll, no point
  var RESTORE_MS = 500;             // the tool comes back after the click that follows the last lift, or after this
  var CLICKS = {                    // the prompts, in order per kind
    pie: ["Click the centre.", "Click the rim.", "Click where the first sector starts."],
    bars: ["Click the zero point.", "Click the value <v>.", "Click the first bar's middle.", "Click the last bar's middle."],
    grouped: ["Click the first group's middle.", "Click the last group's middle."],
    lines: ["Click the first category on the x axis.", "Click the last category on the x axis.", "Click the gridline <v>."]
  };
  var CANCELLED = "Marking cancelled.", MARKED = "Marked.";
  var EVENTS = ["pointerdown", "pointermove", "pointerup", "pointercancel"];
  var run = null;                   // the pick under way, or null

  function host() { return window.hubBoxes; }
  function say(text, actions) { if (host()) { host().say(text, "", actions || []); } }
  function worded(sentence, text) { return sentence.replace("<v>", text); }

  // The sentences of one pick, in the order of its points.
  function sentencesOf(kind, values) {
    var v = values || {}, grid = v.grid || [{}, {}];
    if (kind === "pie") { return CLICKS.pie.slice(); }
    if (kind === "bars") {
      var ends = Number(v.series) > 1 ? CLICKS.grouped : CLICKS.bars.slice(2);
      return [CLICKS.bars[0], worded(CLICKS.bars[1], String((v.known || {}).text || ""))].concat(ends);
    }
    if (kind === "lines") {
      return [CLICKS.lines[0], CLICKS.lines[1], worded(CLICKS.lines[2], String(grid[0].text || "")),
        worded(CLICKS.lines[2], String(grid[1].text || ""))];
    }
    return [];
  }

  // The frame from the points in order.
  function frameOf(kind, points, values) {
    var v = values || {}, grid = v.grid || [{}, {}];
    if (kind === "pie") { return { centre: points[0], rim: points[1], start: points[2] }; }
    if (kind === "bars") {
      return { origin: points[0], known: { at: points[1], value: (v.known || {}).value }, first: points[2], last: points[3] };
    }
    return { x: [points[0], points[1]], y: [{ at: points[2], value: grid[0].value }, { at: points[3], value: grid[1].value }] };
  }

  function point(p, event) {        // the live layer: a zoom during the pick builds a new one (the old answers zeros)
    var shapes = window.hubShapes, info = host().layerInfo(p.page) || {}, layer = host().layerOf(p.page) || p.layer;
    var at = shapes.pointer(layer, event.clientX, event.clientY, info.rotation || 0);
    return [shapes.round4(at[0]), shapes.round4(at[1])];
  }

  // --- the gesture: one pointer, a lift close to its press ---------------------------------------------------------
  function listener(p) {
    return function (event) {
      if (event.type === "pointerdown" && (!host() || host().mode() !== "edit" || !p.target.isConnected)) {
        if (run === p) { cancel(); }                                    // the edit mode or the page view went away
        return;
      }
      event.stopPropagation();
      var known = p.pointers[event.pointerId];
      if (event.type === "pointerdown") {
        p.pointers[event.pointerId] = { x: event.clientX, y: event.clientY, far: event.button > 0 };
        if (Object.keys(p.pointers).length > 1) { p.spoiled = true; }     // a second finger: a pinch places nothing
        return;
      }
      if (!known) { return; }
      if (Math.hypot(event.clientX - known.x, event.clientY - known.y) >= MOVE_PX) { known.far = true; }
      if (event.type === "pointermove") { return; }
      delete p.pointers[event.pointerId];
      var placed = event.type === "pointerup" && !p.spoiled && !known.far;
      if (!Object.keys(p.pointers).length) { p.spoiled = false; }
      if (!placed) { return; }
      event.preventDefault();
      p.points.push(point(p, event));
      refocus(p);
      if (p.points.length < p.sentences.length) { say(p.sentences[p.points.length], [p.cancel]); return; }
      finish(p, true);
      say(MARKED);
      p.onDone(frameOf(p.kind, p.points, p.values));
    };
  }

  // The focus back where it was at the start, so Esc still reaches the window (the page's click moved it).
  function refocus(p) {
    var was = p.focus;
    if (was && was !== document.activeElement && was.isConnected && typeof was.focus === "function") { was.focus({ preventScroll: true }); }
  }

  // The listeners go at once; after the last point (`last`) the tool comes back after the click that follows the
  // lift (or RESTORE_MS); a cancel gives it back at once (no lift, so no click to swallow).
  function finish(p, last) {
    if (run === p) { run = null; }
    EVENTS.forEach(function (type) { p.target.removeEventListener(type, p.listen, { capture: true }); });
    var restored = false;
    function restore() {
      if (restored) { return; }
      restored = true;
      if (p.swallow) { p.target.removeEventListener("click", p.swallow, { capture: true }); }
      if (p.wasText && host() && typeof host().setTool === "function") { host().setTool("text"); }
    }
    if (!last) { restore(); return; }
    p.swallow = function (event) { event.stopPropagation(); restore(); };
    p.target.addEventListener("click", p.swallow, { capture: true });
    window.setTimeout(restore, RESTORE_MS);
  }

  function start(kind, box, values, onDone, onCancel) {
    var boxes = host(), layer = boxes && box ? boxes.layerOf(box.page) : null, sentences = sentencesOf(kind, values);
    if (!layer || !layer.parentElement || !window.hubShapes || !sentences.length) { return false; }
    if (run) { cancel(); }
    var p = { kind: kind, page: box.page, layer: layer, target: layer.parentElement, values: values || {}, points: [],
      pointers: {}, spoiled: false, sentences: sentences, wasText: typeof boxes.tool === "function" && boxes.tool() === "text", focus: document.activeElement,
      onDone: typeof onDone === "function" ? onDone : function () {},
      onCancel: typeof onCancel === "function" ? onCancel : function () {} };
    p.cancel = document.createElement("button");
    p.cancel.type = "button";
    p.cancel.className = "hub-action";
    p.cancel.textContent = "Cancel";
    p.cancel.addEventListener("click", function (event) { event.stopPropagation(); if (run === p) { cancel(); } });
    p.listen = listener(p);
    if (p.wasText && typeof boxes.setTool === "function") { boxes.setTool("rect"); }
    EVENTS.forEach(function (type) { p.target.addEventListener(type, p.listen, { capture: true }); });
    run = p;
    say(sentences[0], [p.cancel]);
    return true;
  }

  function cancel() {
    var p = run;
    if (!p) { return false; }
    finish(p);
    say(CANCELLED);
    p.onCancel();
    return true;
  }

  window.hubChartPick = Object.freeze({ start: start, cancel: cancel, active: function () { return run !== null; } });
}());
