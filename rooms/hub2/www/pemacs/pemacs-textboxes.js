// rooms/hub2/www/pemacs/pemacs-textboxes.js — question boxes (kind "text") on the page: the tool, the click that places one,
// the in-page fields typed in edit mode, the growth with the question, Tab making the next box below, make(options).
// Tab always puts the next box below (the first free place under it, else right under it).
// API: window.hubTextBoxes (frozen): place(page, point) -> Promise<box|null>; next(box) -> Promise<box|null> (the unsent text
//   saved first); make({page, at | rect | line, question, answer, search, force, focus}) -> Promise<{box, free}> (edit mode
//   turned on; rejects {code, sentence} or a sentence); focusQuestion(id), focusAnswer(id) (a coarse pointer opens the Box
//   window instead); decorate(element, box, layerInfo) (hubBoxes.onBoxDrawn: div.hub-textbox-q and div.hub-textbox-a,
//   textareas in edit mode on the primary layer, hubTextBoxView.band otherwise, hubTextBoxView.size always);
//   setAnswer(id, text) -> Promise<box>; answerBlock(box, container, state) (hubTextAnswer's); isText(box); ensureEntry()
//   (the entry "Question and Answer" in the viewer's Text tool dropdown).
// Every change goes through the host (hubBoxes.createBox, editFields). Keys in the fields are the fields' own: Tab in the
// answer makes the next box, Escape focuses the layer, editing keys never reach the layer. Registers boxes.text (hubKeys.on):
// in Keyboard mode a box under the cursor's line, else the tool "text". Capturing pointerdown and click on #viewerContainer.
// Reads hubBoxes, hubTextLayout, hubTextBoxView, hubTextAnswer, hubShapes, hubViewer, hubKeys, hubTextCursor.
// createElement and textContent only; style-property writes only (the live height). ES2017.

(function () {
  "use strict";

  var COARSE = "(pointer: coarse)", TAP_PX = 6, QUESTION_MAX = "500", ANSWER_MAX = "2000";
  var TAP_WORDS = "Tap the page where the question goes.", FAILED = "The question box could not be made.";
  var NO_CURSOR = "Keyboard mode has no cursor on this page.";
  var NO_ROOM = "No free room on p. ", LEFT = 0.08;
  var FREETEXT = 3, NONE = 0;                       // the vendored AnnotationEditorType values
  var floors = {}, drafts = {}, widths = {};        // per box id: the manual height floor, the unsent texts, the width last seen
  var focused = null, press = null, own = false, refocusing = false;

  function host() { return window.hubBoxes || null; }
  function engine() { return window.hubTextLayout || null; }
  function view() { return window.hubTextBoxView || null; }
  function shapes() { return window.hubShapes; }
  function viewer() { return window.hubViewer || null; }
  function coarse() { return window.matchMedia(COARSE).matches; }
  function isText(box) { return !!box && box.kind === "text"; }
  function say(text, cls) { var v = viewer(); if (v) { v.say(typeof text === "string" ? text : FAILED, cls || "", []); } }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || ""; return element;
  }
  function boxById(id) { var h = host(); return h ? h.boxes().filter(function (b) { return b.id === Number(id); })[0] || null : null; }
  function layerInfo(pageNumber) { var h = host(); return h && typeof h.layerInfo === "function" ? h.layerInfo(pageNumber) : null; }
  function lineFraction(dims) { var e = engine(); return e && dims ? (e.FONT_PX * e.LINE) / dims.pageHeight : 0.02; }
  function tolerance(dims) { return lineFraction(dims) / 10; }    // a tenth of a line: smaller changes post nothing
  function soon(fn) { Promise.resolve().then(fn); }               // after the host's synchronous redraw has appended the elements
  function later(fn) { window.requestAnimationFrame(function () { fn(); }); }
  function stringOf(value) { return value === null || value === undefined ? "" : String(value); }
  function draft(id, name) { return drafts[id] && drafts[id][name] !== undefined ? drafts[id][name] : undefined; }
  function keepDraft(id, name, value) { if (!drafts[id]) { drafts[id] = {}; } drafts[id][name] = value; }
  function dropDraft(id, name, value) { if (drafts[id] && drafts[id][name] === value) { delete drafts[id][name]; } }

  // --- the two doors ----------------------------------------------------------------------------------------
  function editOn() {              // edit mode on from the boxes off or from study mode; false without a document
    var h = host(); if (!h || !h.document()) { return false; }
    if (h.mode() !== "edit") { h.setMode("edit"); } return h.mode() === "edit";
  }
  function startTool() {           // the registry's boxes.text: in Keyboard mode a box under the cursor's line, else the tool "Question box"
    if (window.hubKeys && hubKeys.mode() === "keyboard") {
      var at = window.hubTextCursor && hubTextCursor.position();
      if (!at) { say(NO_CURSOR, "refused"); return true; }
      makeBox({ line: at, focus: "question" }).catch(function (why) { say(why && why.sentence ? why.sentence : why, "refused"); });
      return true;
    }
    if (!editOn()) { return false; }
    host().setTool("text"); say(TAP_WORDS); return true;
  }
  function ensureEntry() {         // the Text tool's dropdown gains "Question and answer" once; nothing vendored is edited
    if (document.getElementById("hubTextQA")) { return true; }
    var toolbar = document.getElementById("editorFreeTextParamsToolbar"), container, setter, button;
    if (!toolbar) { return false; }
    container = toolbar.querySelector(".editorParamsToolbarContainer") || toolbar;
    setter = make("div", { "class": "editorParamsSetter" });
    button = make("button", { type: "button", id: "hubTextQA", "class": "hub-text-qa" }, "Question and Answer");
    button.addEventListener("click", function () {
      var v = viewer(), bus = v ? v.bus() : null;
      if (bus) { bus.dispatch("switchannotationeditormode", { source: null, mode: NONE }); }   // the Text tool off
      startTool();
    });
    setter.appendChild(button); container.appendChild(setter); return true;
  }
  function watchTextTool() {       // the entry is made when the Text tool goes on (mode 3), or at once when it already is
    var v = viewer(), app = v ? v.app() : null;
    if (!app || !app.initializedPromise) { document.addEventListener("webviewerloaded", watchTextTool, { once: true }); return; }
    app.initializedPromise.then(function () {
      var bus = v.bus(); if (!bus) { return; }
      bus.on("annotationeditormodechanged", function (event) { if (event && event.mode === FREETEXT) { ensureEntry(); } });
      if (app.pdfViewer && app.pdfViewer.annotationEditorMode === FREETEXT) { ensureEntry(); }
    });
  }

  // --- the click that places ------------------------------------------------------------------------------
  function onPress(event) { press = { x: event.clientX, y: event.clientY, target: event.target }; }
  function onClick(event) {        // on #viewerContainer, capture: a press and release within 6 px on the layer itself, in every mode
    var h = host(), target = event.target, page, li, point;
    if (!h || h.mode() !== "edit" || h.tool() !== "text" || !target || !target.classList || !target.classList.contains("hub-boxes")) { return; }
    if (press && (press.target !== target || Math.hypot(event.clientX - press.x, event.clientY - press.y) >= TAP_PX)) { return; }
    page = Number(target.getAttribute("data-hub-page")); li = layerInfo(page);
    if (!li || li.element !== target || !li.primary) { return; }
    event.stopPropagation(); event.preventDefault();                           // the layer's own tapped does nothing
    point = shapes().pointer(target, event.clientX, event.clientY, li.rotation);
    place(page, { x: point[0], y: point[1] });
  }
  function occupiedOn(pageNumber) {   // the page's text lines (hubTextLayout.occupied) plus the bounds of its boxes
    var h = host(), e = engine();
    return Promise.resolve().then(function () { return e.occupied(pageNumber); }).catch(function () { return []; }).then(function (lines) {
      var others = h.boxes().filter(function (b) { return b.page === pageNumber; }).map(function (b) { return shapes().bounds(b.geometry); });
      return (Array.isArray(lines) ? lines : []).concat(others);
    });
  }
  function place(pageNumber, point) {   // the top-left corner at the pointer, clamped onto the page; no search, no refusal
    var h = host(), e = engine(), li = layerInfo(pageNumber), x, y, wanted;
    if (!h || !e || !li || !point) { return Promise.resolve(null); }
    x = Array.isArray(point) ? point[0] : point.x; y = Array.isArray(point) ? point[1] : point.y;
    wanted = e.clamp({ l: x, t: y, w: e.DEFAULT_WIDTH, h: e.height("", "", e.DEFAULT_WIDTH, li.dims) });
    return create(pageNumber, wanted).then(function (made) { return settle(made, pageNumber); });
  }
  function post(pageNumber, rect, question, answer) {   // the host's createBox: kind text, cover null, no number; a refusal rejects
    var h = host(); own = true;
    return h.createBox(pageNumber, { shape: "rect", geometry: rect, kind: "text", question: question || "", answer: answer || "" })
      .then(function (box) { own = false; return box || null; }, function (why) { own = false; throw why; });
  }
  function create(pageNumber, rect) {   // a refusal is said and answers null
    return post(pageNumber, rect, "", "").catch(function (why) { say(why, "refused"); return null; });
  }
  // A new box: its question
  // is focused once the host has drawn it; on a coarse pointer the sheet form opens on it instead.
  function settle(made, pageNumber, focus) {
    if (!made) { return null; }
    if (focus !== "none") { soon(function () { if (focus === "answer") { focusAnswer(made.id); } else { focusQuestion(made.id); } }); }
    return made;
  }
  function created(box) {          // a box drawn by the editor's drag (the host's kind text): its question is focused
    var h = host(); if (own || !isText(box) || !h || h.mode() !== "edit" || coarse()) { return; }   // the editor's "drawn" opened the sheet already
    later(function () { focusQuestion(box.id); });   // after the editor's select(…, "drawn"), whose form took the focus
  }

  // --- Tab makes the next box below it; the form's button shares it --------------------------------------------
  function flush(id) {             // the unsent text of the in-page fields posted before the next box is made
    var box = boxById(id), q = draft(id, "question"), a = draft(id, "answer");
    if (!box || ((q === undefined || q === stringOf(box.question)) && (a === undefined || a === stringOf(box.answer)))) { return Promise.resolve(box); }
    return commit(id, layerInfo(box.page), q === undefined ? stringOf(box.question) : q, a === undefined ? stringOf(box.answer) : a);
  }
  function next(box) {
    var h = host(), e = engine(), li = box ? layerInfo(box.page) : null;
    if (!h || !e || !li || !isText(box)) { return Promise.resolve(null); }
    return flush(box.id).then(function () {
      var fresh = boxById(box.id) || box, g = shapes().bounds(fresh.geometry), step = lineFraction(li.dims);
      var wanted = e.clamp({ l: g.l, t: g.t + g.h + e.GAP_LINES * step, w: g.w, h: e.height("", "", g.w, li.dims) });
      return occupiedOn(box.page).then(function (occupied) {
        var found = e.layout(wanted, occupied, { step: step, prefer: "down" });
        return create(box.page, found.free ? found.rect : wanted);
      });
    }).then(function (made) { return settle(made, box.page); });
  }

  // --- make(options) for other scripts and the Q key ---------------------------------------------------
  function refusal(code, sentence, page) { var why = { code: code, sentence: sentence }; if (page) { why.page = page; } return Promise.reject(why); }
  function visibleTop(li) {        // the top of the visible part of the page's layer, as a fraction of the page
    var container = document.getElementById("viewerContainer"), r = li.element.getBoundingClientRect(), c;
    if (!container || !(r.height > 0)) { return 0; } c = container.getBoundingClientRect();
    return Math.min(1, Math.max(0, (Math.max(r.top, c.top) - r.top) / r.height));
  }
  function wantedOf(o, page, li, question, answer) {   // the rectangle asked for: rect, at, line or the visible top
    var e = engine(), w = e.DEFAULT_WIDTH, l = LEFT, t = null, r;
    if (o.rect) { return e.clamp(o.rect); }   // as given (the host raises it to the question)
    if (o.at) { l = o.at.x; t = o.at.y; }
    else if (o.line && window.hubTextCursor) {
      r = hubTextCursor.rectOf({ page: page, line: o.line.line, word: 0 });
      if (r) { l = r.l; t = r.t + r.h + e.GAP_LINES * lineFraction(li.dims); }
    }
    if (t === null) { t = visibleTop(li); }
    return e.clamp({ l: l, t: t, w: w, h: e.height(question, answer, w, li.dims) });
  }
  function makeBox(options) {      // Promise<{box, free}>; a rejection is {code, sentence} or the host's sentence
    var o = options || {}, e = engine(), v = viewer(), app = v ? v.app() : null, page, li, question, answer, wanted;
    if (!host() || !e) { return Promise.reject(FAILED); }
    page = Number(o.page || (o.line && o.line.page) || (app && app.page)) || 0;
    if (!editOn()) { return Promise.reject(FAILED); }
    li = layerInfo(page); if (!li) { return Promise.reject("The page is not shown."); }
    question = stringOf(o.question); answer = stringOf(o.answer); wanted = wantedOf(o, page, li, question, answer);
    return (o.search ? occupiedOn(page).then(function (occupied) {
      var found = e.layout(wanted, occupied, { step: lineFraction(li.dims), prefer: "down" });
      if (!found.free && !o.force) { return refusal("no-space", NO_ROOM + page + ".", page); }
      return { rect: found.free ? found.rect : wanted, free: found.free };
    }) : Promise.resolve({ rect: wanted, free: true })).then(function (found) {
      return post(page, found.rect, question, answer).then(function (made) {
        return { box: settle(made, page, o.focus === "answer" || o.focus === "none" ? o.focus : "question"), free: found.free };
      });
    });
  }

  // --- the focus ------------------------------------------------------------------------------------------
  function fieldOf(id, cls) { return document.querySelector('.hub-boxes-editing > .hub-box[data-hub-box="' + Number(id) + '"] .' + cls); }
  function offScreen(element) {
    var container = document.getElementById("viewerContainer"), r = element.getBoundingClientRect(), c;
    if (!container) { return false; } c = container.getBoundingClientRect();
    return r.bottom < c.top || r.top > c.bottom || r.right < c.left || r.left > c.right;
  }
  function focusField(id, cls, tries) {
    var h = host(), field = fieldOf(id, cls), box, n = tries || 0;
    if (coarse()) { if (h) { h.select(id, "drawn"); } return true; }    // the sheet form with Question focused
    // The side form's first opening narrows the viewer, so pdf.js redraws the pages and the box's layer comes back a few
    // frames later: the field is looked for again for up to 40 frames.
    if (!field) { if (n < 40) { later(function () { focusField(id, cls, n + 1); }); } return false; }
    box = field.closest(".hub-box"); if (box && offScreen(box)) { box.scrollIntoView({ block: "nearest" }); }
    field.focus({ preventScroll: true }); return true;                  // the caret only: select() nothing
  }
  function focusQuestion(id) { return focusField(id, "hub-textbox-question"); }
  function focusAnswer(id) { return focusField(id, "hub-textbox-answer"); }
  function selectOwn(id) {         // a field's focus selects its box (so Esc, Delete and the undo scope act on it)
    var h = host(), editor = h ? h.editor() : null, chosen = editor ? editor.selected() : [];
    if (!h || h.mode() !== "edit" || (chosen.length === 1 && chosen[0] === Number(id))) { return false; }
    h.select(id); return true;
  }
  function leave(field, element, li) {   // Escape: the field blurred, the layer focused, the box still selected
    var layer = li && li.element && li.element.hasAttribute("tabindex") ? li.element : element;
    field.blur(); if (layer && layer.isConnected) { layer.focus({ preventScroll: true }); }
  }

  // --- the posts: one editFields per change -----------------------------------------------------------
  function neededHeight(box, question, answer, li) {   // the question's height for the box's width (the answer scrolls), never under the manual floor
    var e = engine(), g = shapes().bounds(box.geometry);
    return Math.max(e.height(question, "", g.w, li.dims), floors[box.id] || 0);
  }
  function commit(id, li, question, answer) {   // the texts that differ and, when a new question needs more, the height: one post, one undo step (an answer or a shorter text resizes nothing)
    var h = host(), box = boxById(id), patch = {}, g, needed;
    if (!h || !box) { return Promise.resolve(null); }
    if (question !== stringOf(box.question)) { patch.question = question; }
    if (answer !== stringOf(box.answer)) { patch.answer = answer; }
    if (engine() && li) {
      g = shapes().bounds(box.geometry); needed = neededHeight(box, question, answer, li);
      if ("question" in patch && needed - g.h > tolerance(li.dims)) { patch.geometry = { l: g.l, t: g.t, w: g.w, h: needed }; }
    }
    if (!Object.keys(patch).length) { dropDraft(id, "question", question); dropDraft(id, "answer", answer); return Promise.resolve(box); }
    return h.editFields(id, patch).then(function (stored) { dropDraft(id, "question", question); dropDraft(id, "answer", answer); return stored; },
      function (why) { say(why, "refused"); return null; });
  }
  function sizeBand(field, box, question, li) {   // the question field's own height: its band at scale 1 times the page's scale (a style property)
    var e = engine(); if (!e || !li || !li.dims || !field) { return; }
    field.style.height = "calc(" + e.measure(question, "", shapes().bounds(box.geometry).w * li.dims.pageWidth).bandPx + "px * var(--total-scale-factor, 1))";
  }
  function grow(element, box, li, question, answer, questionField) {   // live while typing: the element's height follows the question (a style property)
    var v = view(), live;
    if (!engine() || !li) { return; }
    live = v && li.dims ? Math.max(v.need(Object.assign({}, box, { question: question }), li.dims), shapes().bounds(box.geometry).h) : neededHeight(box, question, answer, li);
    element.style.height = (live * 100) + "%"; sizeBand(questionField, box, question, li);
  }
  function changed(box) {          // hubBoxes.onChange: a stored height above the text is a manual floor (the host raises a drawn or resized box to its text in that post)
    var e = engine(), li = box ? layerInfo(box.page) : null, g, needed;
    if (!isText(box) || !e || !li) { return; }
    g = shapes().bounds(box.geometry); needed = e.height(stringOf(box.question), "", g.w, li.dims);
    if (g.h > needed + tolerance(li.dims)) { floors[box.id] = g.h; } else { delete floors[box.id]; }
    widths[box.id] = g.w;
  }
  function setAnswer(id, text) { var h = host(); return h ? h.editFields(id, { answer: text }) : Promise.reject("The answer cannot be changed here."); }

  // --- the fields ---------------------------------------------------------------------------------------
  function onFieldKey(event, inAnswer, box, element, li, field) {
    var key = event.key, chord = event.ctrlKey || event.metaKey, undo = chord && !event.altKey && ["z", "Z", "y", "Y"].indexOf(key) !== -1;
    if (key === "Tab" && !event.shiftKey && inAnswer) { event.preventDefault(); event.stopPropagation(); next(boxById(box.id) || box); return; }
    if (key === "Escape" || key === "Esc") { event.preventDefault(); event.stopPropagation(); leave(field, element, li); return; }
    if (undo || key === "Backspace" || key === "Delete" || key === "Enter") { event.stopPropagation(); return; }   // the textarea's own undo and editing keys, a chord too: never the boxes scope or the layer's Delete
    if (chord || event.altKey) { return; }                   // the other chords reach the registry
    event.stopPropagation();                                 // typing never reaches the layer's keys (Delete, Enter)
  }
  function wire(element, box, li, name, field, other) {
    var inAnswer = name === "answer", id = box.id, sent = false;   // sent: this focus's change event has posted
    field.addEventListener("pointerdown", function (event) { if (!coarse()) { event.stopPropagation(); } });   // no drag from inside
    field.addEventListener("focus", function () {
      focused = { id: id, name: name }; sent = false;
      if (refocusing || !selectOwn(id)) { return; }
      if (document.activeElement !== field) { refocusing = true; try { field.focus({ preventScroll: true }); } finally { refocusing = false; } }   // the host's select moved it
    });
    field.addEventListener("blur", function () {
      if (focused && focused.id === id && focused.name === name) { focused = null; }
      // A field drawn again after a post holds its unsent text from the start, so the browser fires no change for it: the blur posts it.
      if (!sent && draft(id, name) !== undefined) { flush(id); }
    });
    field.addEventListener("input", function () {
      keepDraft(id, name, field.value); if (focused && focused.id === id) { focused.caret = field.selectionEnd; }
      grow(element, box, li, inAnswer ? other.value : field.value, inAnswer ? field.value : other.value, inAnswer ? other : field);
    });
    field.addEventListener("change", function () { sent = true; commit(id, li, inAnswer ? other.value : field.value, inAnswer ? field.value : other.value); });
    field.addEventListener("keydown", function (event) { onFieldKey(event, inAnswer, box, element, li, field); });
    if (coarse()) { field.readOnly = true; field.tabIndex = -1; }
  }
  function fieldFor(box, name, cls, label, max) {
    var field = make("textarea", { "class": cls, maxlength: max, "aria-label": label }), kept = draft(box.id, name);
    if (name === "question") { field.setAttribute("rows", "1"); }
    field.value = kept !== undefined ? kept : stringOf(box[name]); return field;
  }
  function again(box, field, name) {   // the fresh element of a field that held the focus when the host redrew the layer
    if (!focused || focused.id !== box.id || focused.name !== name) { return; }
    var caret = focused.caret;
    soon(function () {
      if (!field.isConnected) { later(function () { if (field.isConnected) { again(box, field, name); } }); return; }
      if (document.activeElement === field || !focused || focused.id !== box.id) { return; }
      refocusing = true; try { field.focus({ preventScroll: true }); } finally { refocusing = false; }
      if (typeof caret === "number") { try { field.setSelectionRange(caret, caret); } catch (error) { /* a caret outside the text */ } }
    });
  }
  function decorate(element, box, li) {   // hubBoxes.onBoxDrawn: every drawn box; question boxes only
    var h = host(), editing, q, a, qf, af, e = engine();
    if (!isText(box) || !element || !h) { return; }
    editing = !!li && li.primary && h.mode() === "edit";
    element.classList.add("hub-textbox");
    q = make("div", { "class": "hub-textbox-q" }); a = make("div", { "class": "hub-textbox-a" });
    if (editing) {
      qf = fieldFor(box, "question", "hub-textbox-question", "Question", QUESTION_MAX); af = fieldFor(box, "answer", "hub-textbox-answer", "Answer", ANSWER_MAX);
      wire(element, box, li, "question", qf, af); wire(element, box, li, "answer", af, qf);
      q.appendChild(qf); a.appendChild(af); sizeBand(qf, box, qf.value, li);
      if (e && li.dims && widths[box.id] === undefined) { changed(box); }   // a box first seen: its floor (a stored height above its text)
      again(box, qf, "question"); again(box, af, "answer");
    } else if (view()) {
      view().band(q, a, box, li);            // pictures and formulas in a read-only state
    } else {
      q.textContent = stringOf(box.question); a.textContent = stringOf(box.answer);
    }
    element.appendChild(q); element.appendChild(a);
    if (view()) { view().size(element, box, li); }   // the display height, the grip, the one post on select
  }
  function answerBlock(box, container, state) {
    return window.hubTextAnswer ? window.hubTextAnswer.answerBlock(box, container, state) : undefined;
  }

  window.hubTextBoxes = Object.freeze({
    place: place, next: next, make: makeBox, focusQuestion: focusQuestion, focusAnswer: focusAnswer, decorate: decorate,
    setAnswer: setAnswer, answerBlock: answerBlock, isText: isText, ensureEntry: ensureEntry
  });

  // --- the start -------------------------------------------------------------------------------------------------------
  (function start() {
    var h = host();
    function listen() {            // viewer.html loads this in its head: #viewerContainer exists at DOMContentLoaded only
      var container = document.getElementById("viewerContainer");
      if (container) { container.addEventListener("pointerdown", onPress, true); container.addEventListener("click", onClick, true); }
    }
    if (window.hubKeys) { window.hubKeys.on("boxes.text", startTool); }
    if (h) {
      if (typeof h.onBoxDrawn === "function") { h.onBoxDrawn(decorate); }
      h.onBoxCreated(created); h.onChange(changed);
    }
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", listen, { once: true }); } else { listen(); }
    if (viewer()) { watchTextTool(); }
  }());
}());
