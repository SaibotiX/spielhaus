// rooms/hub2/www/pemacs/pemacs-box-study.js — the study rules of the boxes: the tap policy, the tap reset, the scroll rule.
// Registers hubBoxes.register("study", {tapped(box, event), resetAsked(), revealed(number), clear(), keepOpen(on), locked()}).
// The policy: a question box (kind "text") and a box with a chart always ask first; else settings().open "two" asks first
// and "one" reveals at once. The first tap asks (the popover opens; a question box's "Your answer" is focused on a fine
// pointer), the second reveals; a tap on a revealed box hides its group.
// The reset: a tap (pointerup within 10 px and 500 ms of its pointerdown) outside the popover, the chart's answering surface
// and the asked group's members hides every asked group and closes the popover, after the tap's click (or 350 ms later).
// The scroll rule: one animation frame after the last scroll, a revealed group with no element inside its scroll
// container's rectangle goes hidden (not after Reveal All). keepOpen(true) suspends the reset and the scroll rule.
// Reads window.hubBoxes (setGroup, reveal, ask, settings, elementsOf, closePopover, popoverId, stateOf, groupOf, boxes,
// allRevealed, mode) and window.hubBoxHit. Listeners on document: capturing pointerdown and pointerup, bubbling click,
// passive capturing scroll. No markup, no style writes. Nothing stored. ES2017.
(function () {
  "use strict";

  var TAP_PX = 10, TAP_MS = 500, FLUSH_MS = 350;
  var keep = false, press = null, frame = 0, pending = null;
  var SPARED = "#hubBoxPopover, section.hub-panel[data-hub-panel=\"popover\"], div.hub-chart-input, section.hub-panel[data-hub-panel=\"chart\"], section.hub-panel[data-hub-panel=\"sketch\"]";

  function host() { return window.hubBoxes; }
  function some(list, fn) { return Array.prototype.some.call(list, fn); }
  function boxById(id) { return host().boxes().filter(function (b) { return b.id === Number(id); })[0] || null; }
  function needsTwo(box) { return box.kind === "text" || !!box.chart || host().settings().open === "two"; }

  // --- the taps ------------------------------------------------------------------------------------------------------
  function focusAnswer() {
    if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) { return; }
    window.requestAnimationFrame(function () { var field = document.getElementById("hubBoxAnswer"); if (field) { field.focus({ preventScroll: true }); } });
  }
  function tapped(box) {
    var h = host(), now = h.stateOf(box.id);
    if (now === "revealed") { h.setGroup(box.number, "hidden"); h.closePopover(); return; }
    if (now === "asked" || !needsTwo(box)) { h.reveal(box); } else { h.ask(box); if (box.kind === "text") { focusAnswer(); } }
  }

  // --- the tap reset ---------------------------------------------------------------------------------------------------
  function keepOpen(on) { keep = !!on; }
  function askedNumbers() {
    var h = host(), numbers = {};
    h.boxes().forEach(function (b) { if (h.stateOf(b.id) === "asked") { numbers[b.number] = true; } });
    return Object.keys(numbers).map(Number);
  }
  function resetAsked() {
    if (keep) { return; }
    var h = host(), numbers = askedNumbers();
    numbers.forEach(function (n) { h.setGroup(n, "hidden"); });
    if (numbers.length) { h.closePopover(); }
  }
  function flushReset() {
    var h = host(), numbers = pending, id, open;
    pending = null;
    if (!numbers || keep || !h) { return; }
    numbers.forEach(function (n) { if (h.groupOf(n).some(function (b) { return h.stateOf(b.id) === "asked"; })) { h.setGroup(n, "hidden"); } });
    id = h.popoverId(); open = id !== null && id !== undefined ? boxById(id) : null;
    if (open && numbers.indexOf(open.number) !== -1 && h.stateOf(open.id) === "hidden") { h.closePopover(); }
  }
  function askedMember(target, event) {
    var layer = target.closest(".hub-boxes"), el = layer && layer.classList.contains("hub-boxes-study") && window.hubBoxHit
      ? window.hubBoxHit.smallestAt({ layer: layer, event: event, find: boxById }) : target.closest(".hub-box");
    var box = el ? boxById(el.getAttribute("data-hub-box")) : null;
    return !!box && host().stateOf(box.id) === "asked";
  }
  document.addEventListener("pointerdown", function (event) { press = { x: event.clientX, y: event.clientY, at: Date.now() }; }, true);
  document.addEventListener("pointerup", function (event) {
    var p = press, target = event.target && event.target.closest ? event.target : null;
    press = null;
    if (!p || keep || !target || !host()) { return; }
    if (Math.hypot(event.clientX - p.x, event.clientY - p.y) > TAP_PX || Date.now() - p.at > TAP_MS) { return; }
    if (target.closest(SPARED) || askedMember(target, event)) { return; }
    pending = askedNumbers();
    if (pending.length) { window.setTimeout(flushReset, FLUSH_MS); } else { pending = null; }
  }, true);
  document.addEventListener("click", flushReset);

  // --- the scroll rule ---------------------------------------------------------------------------------------------------
  function scroller(el) {
    var node = el.parentElement, style;
    while (node && node !== document.body) {
      style = window.getComputedStyle(node);
      if (/(auto|scroll)/.test(style.overflowY + " " + style.overflowX)) { return node; }
      node = node.parentElement;
    }
    return null;
  }
  function inView(el) {
    var r = el.getBoundingClientRect(), s = scroller(el);
    var c = s ? s.getBoundingClientRect() : { top: 0, left: 0, bottom: window.innerHeight, right: window.innerWidth };
    return r.bottom > c.top && r.top < c.bottom && r.right > c.left && r.left < c.right;
  }
  function closeOutOfView() {
    var h = host(), numbers = {}, id;
    if (!h || keep || h.mode() === "off" || h.allRevealed()) { return; }
    h.boxes().forEach(function (b) { if (h.stateOf(b.id) === "revealed") { numbers[b.number] = true; } });
    Object.keys(numbers).forEach(function (n) {
      if (!h.groupOf(Number(n)).some(function (b) { return some(h.elementsOf(b.id), inView); })) { h.setGroup(Number(n), "hidden"); }
    });
    id = h.popoverId();
    if (id !== null && id !== undefined && h.stateOf(id) === "hidden") { h.closePopover(); }
  }
  document.addEventListener("scroll", function () {
    if (keep) { return; }
    if (frame) { window.cancelAnimationFrame(frame); }
    frame = window.requestAnimationFrame(function () { frame = 0; closeOutOfView(); });
  }, { capture: true, passive: true });

  if (window.hubBoxes) {
    window.hubBoxes.register("study", { tapped: tapped, resetAsked: resetAsked, revealed: function () { /* no locks now */ },
      clear: function () { pending = null; }, keepOpen: keepOpen, locked: function () { return false; } });
  }
}());
