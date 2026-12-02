// rooms/hub2/www/pemacs/pemacs-box-popover.js — the box's window in study mode (the frame's anchored window "popover").
// The question, hint and answer are plain text here.
// API: window.hubBoxPopover (frozen): open(box, state, options) ("asked" | "revealed"; a second open of the same box changes
//   the state in place; options.detached opens without an anchor), close(), isOpen(), addPopoverTool(fn, {place})
//   (fn(box, container, state) at every open and state change; place "question" draws right after the question, "actions"
//   in the button row, none at the end), answerOf(id) (the typed answer), forgetAnswers().
// Content of div#hubBoxPopover, top to bottom: the group's question (p.hub-box-popover-question), "Hint"
//   (button#hubBoxHintButton, aria-expanded) and its text (#hubBoxHintBlock), the question tools' line, the answer picture
//   (#hubBoxPicture: hubRegion.prepare at the ask, hubRegion.answer at the reveal; never for a question box), the answer
//   text (#hubBoxAnswerText, once revealed), "Your answer" (textarea#hubBoxAnswer, question boxes only, kept per box while
//   the file is open), the row Show/Hide (#hubBoxShow, which clicks the box so the host's tap rule moves the state), the tools.
// The window: hubFrame.open("popover", {kind: "anchored", title "Question" 320 px | "Answer" 520 px, anchor the tapped
//   box's element, side below, stored}); every close path ends in onClose, which resets an asked group (hubBoxes.resetAsked).
// Reads window.hubBoxes, hubFrame, hubRegion. One capturing click listener on document (the element last tapped).
// createElement and textContent only; no style-property writes. Nothing stored in the browser. ES2017.
(function () {
  "use strict";

  var WIDTH = 320, WIDE = 520, PAD = 16, GAP = 32;
  var tools = [], answers = new Map();
  var st = { box: null, state: "", element: null, lastTapped: null, options: null, seq: 0, hint: false, detached: false };
  var root = null, parts = {};

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    if (text) { element.textContent = text; }
    return element;
  }
  function child(parent, tag, attributes, text) { return parent.appendChild(make(tag, attributes, text)); }
  function empty(node) { node.textContent = ""; }
  function host() { return window.hubBoxes || null; }
  function frame() { return window.hubFrame || null; }
  function all() { var h = host(); return h ? h.boxes() : []; }
  function boxOf(id) { return all().filter(function (b) { return b.id === Number(id); })[0] || null; }
  function group(box) { return all().filter(function (b) { return b.number === box.number; }); }
  // A word of the group: the box's own when it has one, else the first member's that is not empty.
  function wordOf(box, name) {
    var fresh = boxOf(box.id) || box, own = String(fresh[name] || "");
    if (own.trim()) { return own; }
    return group(fresh).map(function (b) { return String(b[name] || ""); }).filter(function (w) { return w.trim(); })[0] || "";
  }

  function build() {
    if (root) { return root; }
    root = make("div", { id: "hubBoxPopover", "class": "hub-box-popover", "aria-label": "Box", tabindex: "-1" });
    root.hidden = true;
    var line = child(root, "div", { "class": "hub-box-popover-question-row" });
    parts.question = child(line, "p", { "class": "hub-box-popover-question" });
    parts.hintButton = child(line, "button", { type: "button", id: "hubBoxHintButton", "class": "hub-box-hint-button", "aria-expanded": "false", "aria-controls": "hubBoxHintBlock" }, "Hint");
    parts.hintButton.addEventListener("click", function () { st.hint = !st.hint; paintHint(); });
    parts.hint = child(root, "p", { id: "hubBoxHintBlock", "class": "hub-box-popover-hint" });
    parts.questionLine = child(root, "div", { "class": "hub-box-popover-line" });
    parts.picture = child(root, "div", { id: "hubBoxPicture", "class": "hub-box-popover-picture" });
    parts.answerText = child(root, "p", { id: "hubBoxAnswerText", "class": "hub-box-popover-answer-text" });
    parts.field = child(root, "div", { "class": "hub-box-popover-answer" });
    child(parts.field, "label", { "for": "hubBoxAnswer" }, "Your Answer");
    parts.answer = child(parts.field, "textarea", { id: "hubBoxAnswer", rows: "2", maxlength: "2000" });
    parts.answer.addEventListener("input", function () { if (st.box) { answers.set(st.box.id, parts.answer.value); } });
    var row = child(root, "div", { "class": "hub-box-popover-buttons", "data-hub-sheet-actions": "" });
    parts.show = child(row, "button", { type: "button", id: "hubBoxShow" }, "Show");
    parts.show.addEventListener("click", toggleShown);
    parts.actionsLine = child(row, "div", { "class": "hub-box-popover-line" });
    parts.tools = child(root, "div", { "class": "hub-box-popover-tools" });
    return root;
  }
  function paintHint() {
    var hint = st.box ? wordOf(st.box, "hint") : "";
    parts.hintButton.hidden = !hint.trim(); parts.hintButton.setAttribute("aria-expanded", String(st.hint && !!hint.trim()));
    parts.hint.textContent = hint; parts.hint.hidden = !st.hint || !hint.trim();
  }
  function fill(box) {
    var revealed = st.state === "revealed", question = wordOf(box, "question"), answer = wordOf(box, "answer");
    parts.question.textContent = question; parts.question.hidden = !question.trim();
    paintHint();
    parts.answerText.textContent = revealed ? answer : ""; parts.answerText.hidden = !revealed || !answer.trim();
    parts.field.hidden = box.kind !== "text";
    parts.show.textContent = revealed ? "Hide" : "Show";
    drawTools(box);
  }
  function drawTools(box) {
    var slots = { "": parts.tools, actions: parts.actionsLine, question: parts.questionLine };
    Object.keys(slots).forEach(function (place) { empty(slots[place]); });
    tools.forEach(function (tool) { try { tool.fn(box, slots[tool.place], st.state); } catch (error) { /* the other tools still draw */ } });
    Object.keys(slots).forEach(function (place) { slots[place].hidden = !slots[place].firstChild; });
  }

  // --- the answer picture: rendered live by hubRegion, never stored ----------------------------------------------------------
  function region() { return window.hubRegion || null; }
  function pictureWidth() { return Math.min(WIDE - PAD, window.innerWidth - GAP); }
  function preparePicture(box) {
    var r = region();
    if (box.kind === "text" || !r) { return; }
    Promise.resolve().then(function () { return r.prepare(box, { width: pictureWidth() }); }).catch(function () { /* drawn at the reveal */ });
  }
  function drawPicture(box) {
    var r = region(), seq = (st.seq += 1);
    empty(parts.picture); parts.picture.hidden = box.kind === "text";
    if (box.kind === "text") { return; }
    if (!r) { notDrawn(); return; }
    Promise.resolve().then(function () { return r.answer(box, { width: pictureWidth() }); }).then(function (canvas) {
      if (seq !== st.seq) { return; }
      empty(parts.picture); if (canvas) { parts.picture.appendChild(canvas); }
    }, function () { if (seq === st.seq) { notDrawn(); } });
  }
  function notDrawn() { empty(parts.picture); child(parts.picture, "p", { "class": "hub-line hub-line-refused" }, "Not drawn."); }

  // --- Show and Hide: the box's own tap rule --------------------------------------------------------------------------------
  function toggleShown() {
    var box = st.box, from = st.state, want = from === "revealed" ? "hub-box-hidden" : "hub-box-revealed";
    for (var tries = 0; tries < 3 && st.box === box && st.state === from; tries += 1) {
      var el = st.element && st.element.isConnected ? st.element : elementOf(box);
      if (!el || el.classList.contains(want)) { return; }
      st.element = el; el.click();
    }
  }
  function elementOf(box) {
    var last = st.lastTapped;
    if (last && last.isConnected && last.getAttribute("data-hub-box") === String(box.id)) { return last; }
    var found = Array.prototype.slice.call(document.querySelectorAll('.hub-box[data-hub-box="' + Number(box.id) + '"]'));
    var seen = found.filter(function (el) { var r = el.getBoundingClientRect(); return r.bottom > 0 && r.right > 0 && r.top < window.innerHeight && r.left < window.innerWidth; });
    return seen[0] || found[0] || null;
  }
  function anchor() { if (!(st.element && st.element.isConnected)) { st.element = elementOf(st.box); } return st.element; }
  function follow() {           // after a redraw the window follows the fresh element of its box
    if (!isOpen() || !st.options || st.detached || (st.element && st.element.isConnected)) { return; }
    st.element = null; var el = anchor(); if (!el) { return; }
    st.options.anchor = el; frame().open("popover", { anchor: el });
  }

  // --- open and close -------------------------------------------------------------------------------------------------------
  function closed() {
    var asked = st.state === "asked";
    if (root) { root.hidden = true; }
    st.box = null; st.state = ""; st.element = null; st.options = null; st.seq += 1; st.hint = false;
    if (asked && host()) { host().resetAsked(); }
  }
  function open(box, state, options) {
    var f = frame();
    if (!box || !f) { return; }
    build();
    var same = isOpen() && st.box && st.box.id === box.id, revealed = state === "revealed";
    if (!same) { st.element = null; st.hint = false; parts.answer.value = answers.get(box.id) || ""; }
    st.box = box; st.detached = !!(options && options.detached); st.state = revealed ? "revealed" : "asked";
    var members = group(box);
    root.setAttribute("aria-label", members.length > 1 ? "Group of " + members.length + " boxes" : "Box");
    fill(box);
    root.hidden = false;
    st.options = { kind: "anchored", title: revealed ? "Answer" : "Question", width: revealed ? WIDE : WIDTH, mount: root,
      anchor: st.detached ? null : anchor(), side: "below", stored: true, closeOutside: false, onClose: closed };
    f.open("popover", st.options);
    if (revealed) { if (!same || !parts.picture.firstChild) { drawPicture(box); } }
    else { empty(parts.picture); parts.picture.hidden = true; preparePicture(box); }
    if (!same && !root.contains(document.activeElement)) { root.focus({ preventScroll: true }); }
  }
  function close() { var f = frame(); if (f && isOpen()) { f.close("popover"); } }
  function isOpen() { var f = frame(); return !!root && !!st.box && !!f && f.isOpen("popover"); }

  document.addEventListener("click", function (event) {   // capture: before the layer's own click opens the window
    var el = event.target && event.target.closest ? event.target.closest(".hub-box") : null;
    if (el) { st.lastTapped = el; }
  }, true);
  if (host()) {
    host().onChange(function () {
      if (isOpen()) { var fresh = boxOf(st.box.id); if (!fresh) { close(); return; } st.box = fresh; fill(fresh); }
      follow();
    });
  }

  window.hubBoxPopover = Object.freeze({
    open: open, close: close, isOpen: isOpen,
    addPopoverTool: function (fn, options) {
      var place = options && options.place;
      if (typeof fn === "function") { tools.push({ fn: fn, place: place === "actions" || place === "question" ? place : "" }); }
    },
    answerOf: function (id) { return answers.get(Number(id)) || ""; },
    forgetAnswers: function () { answers.clear(); if (root && st.box) { parts.answer.value = ""; } }
  });
}());
