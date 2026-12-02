// rooms/hub2/www/pemacs/pemacs-textcopy.js — copying text in the boxes' edit mode: a right-button drag selects the page's words under the editing layer, so Ctrl+C copies them.
// A capture pointerdown on #viewerContainer starts a gesture for the right button of a mouse without Shift, the boxes
// in edit mode, no Keyboard-mode mark standing, the press on the primary pane's editing layer. The layer gets
// hub-boxes-passing (pointer-events none) and the caret under the pointer (caretPositionFromPoint, else
// caretRangeFromPoint, inside a .textLayer) extends the selection from the press's caret once the pointer moved 4 px.
// The release removes the class and the listeners; the selection stays. A one-shot capture contextmenu listener
// cancels the browser's menu for a plain right click on the layer (removed 1 s after the release).
// API window.hubTextCopy (frozen): selectBetween(x0, y0, x1, y1) -> bool, active() -> bool.
// Reads hubBoxes (mode, layerInfo), hubTextCursor.mark. Listeners on #viewerContainer only; posts nothing; stores
// nothing; no key listener. ES2017.

(function () {
  "use strict";

  var PASSING = "hub-boxes-passing";
  var MOVE_PX = 4;              // the distance from the press before a move selects
  var MENU_MS = 1000;           // the menu's cancel is removed this long after the release
  var container = null;
  var press = null;             // {id, layer, x, y, anchor, moved} while the right button is held
  var armed = false, menuTimer = 0;
  var ENDS = ["pointerup", "pointercancel", "lostpointercapture"];

  // --- the caret ---------------------------------------------------------------------------------------------------
  function inTextLayer(node) {
    var element = node ? (node.nodeType === 1 ? node : node.parentElement) : null;
    return !!(element && element.closest && element.closest(".textLayer") && container && container.contains(element));
  }
  function caretAt(x, y) {         // {node, offset} of the caret under the client point, or null outside a text layer
    var node = null, offset = 0, found;
    if (typeof document.caretPositionFromPoint === "function") {
      found = document.caretPositionFromPoint(x, y);
      if (found) { node = found.offsetNode; offset = found.offset; }
    } else if (typeof document.caretRangeFromPoint === "function") {
      found = document.caretRangeFromPoint(x, y);
      if (found) { node = found.startContainer; offset = found.startOffset; }
    }
    return inTextLayer(node) ? { node: node, offset: offset } : null;
  }
  function editingLayers() {
    return container ? Array.prototype.slice.call(container.querySelectorAll(".hub-boxes.hub-boxes-editing")) : [];
  }
  function readCaret(x, y) {       // every editing layer passed through for the reading, then restored at once
    var added = editingLayers().filter(function (layer) { return !layer.classList.contains(PASSING); });
    added.forEach(function (layer) { layer.classList.add(PASSING); });
    try { return caretAt(x, y); } finally { added.forEach(function (layer) { layer.classList.remove(PASSING); }); }
  }
  function extendTo(anchor, x, y) {   // the text from the anchor to the caret at (x, y) selected
    var focus = readCaret(x, y), selection = window.getSelection();
    if (!anchor || !focus || !selection) { return false; }
    selection.setBaseAndExtent(anchor.node, anchor.offset, focus.node, focus.offset);
    return !selection.isCollapsed && selection.toString() !== "";
  }
  function selectBetween(x0, y0, x1, y1) {
    var anchor = readCaret(Number(x0), Number(y0));
    return anchor ? extendTo(anchor, Number(x1), Number(y1)) : false;
  }

  // --- the browser's menu ------------------------------------------------------------------------------
  function onMenu(event) { if (event.shiftKey) { return; } event.preventDefault(); disarm(); }   // Shift+right click keeps its menu
  function arm() {
    window.clearTimeout(menuTimer); menuTimer = 0;
    if (!armed && container) { container.addEventListener("contextmenu", onMenu, true); armed = true; }
  }
  function disarm() {
    window.clearTimeout(menuTimer); menuTimer = 0;
    if (armed && container) { container.removeEventListener("contextmenu", onMenu, true); }
    armed = false;
  }
  function disarmLater() { if (armed) { window.clearTimeout(menuTimer); menuTimer = window.setTimeout(disarm, MENU_MS); } }

  // --- the gesture -------------------------------------------------------------------------------------------------
  function editingLayerOf(target) {   // the primary pane's editing layer holding the press, or null
    var boxes = window.hubBoxes, layer, info;
    if (!target || !target.closest || !boxes || typeof boxes.layerInfo !== "function") { return null; }
    layer = target.closest(".hub-boxes.hub-boxes-editing");
    if (!layer || !container.contains(layer)) { return null; }
    info = boxes.layerInfo(Number(layer.getAttribute("data-hub-page")));
    return info && info.primary && info.element === layer ? layer : null;
  }
  function markStands() { return !!(window.hubTextCursor && window.hubTextCursor.mark()); }
  function onDown(event) {
    var layer;
    if (event.button !== 2 || event.pointerType !== "mouse" || event.shiftKey) { return; }
    if (!window.hubBoxes || window.hubBoxes.mode() !== "edit" || markStands()) { return; }
    layer = editingLayerOf(event.target);
    if (!layer) { return; }
    if (press) { finish(); }
    arm();                                   // a plain right click on the editing layer shows no menu
    layer.classList.add(PASSING);
    press = { id: event.pointerId, layer: layer, x: event.clientX, y: event.clientY, anchor: null, moved: false };
    press.anchor = caretAt(event.clientX, event.clientY);
    if (!press.anchor) { layer.classList.remove(PASSING); }   // not over the page's text: nothing to select
    container.addEventListener("pointermove", onMove, true);
    ENDS.forEach(function (name) { container.addEventListener(name, onEnd, true); });
    try { container.setPointerCapture(event.pointerId); } catch (error) { /* the release still ends the gesture */ }
  }
  function onMove(event) {
    if (!press || event.pointerId !== press.id || !press.anchor) { return; }
    if (!press.moved && Math.hypot(event.clientX - press.x, event.clientY - press.y) < MOVE_PX) { return; }
    press.moved = true;
    extendTo(press.anchor, event.clientX, event.clientY);
  }
  function onEnd(event) { if (press && event.pointerId === press.id) { finish(); } }
  function finish() {
    var ended = press;
    press = null;
    if (!ended) { return; }
    ended.layer.classList.remove(PASSING);
    container.removeEventListener("pointermove", onMove, true);
    ENDS.forEach(function (name) { container.removeEventListener(name, onEnd, true); });
    try {
      if (container.hasPointerCapture(ended.id)) { container.releasePointerCapture(ended.id); }
    } catch (error) { /* already released */ }
    disarmLater();
  }
  function active() { return !!(press && press.anchor); }

  window.hubTextCopy = Object.freeze({ selectBetween: selectBetween, active: active });

  // --- the start ---------------------------------------------------------------------------------------------------
  function listen() {             // viewer.html loads the scripts in its head: #viewerContainer exists at DOMContentLoaded
    container = document.getElementById("viewerContainer");
    if (container) { container.addEventListener("pointerdown", onDown, true); }
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", listen, { once: true }); } else { listen(); }
})();
