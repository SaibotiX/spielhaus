// rooms/hub2/www/pemacs/pemacs-boxes.js — the host of the boxes (image occlusion): the file state in memory, saved whole
// through pemacsStore; the layer over every rendered page; edit, study and off; the study states; the editor's host.
// No fetch, no post: state.load() once per opened document, state.save(state) after every
// change (debounce 300 ms, one in flight, the next queued; a conflict merges the newer state with the local edits by box
// id (pemacsBoxSync.merge, against the last state the server acknowledged) and saves the merge; a refusal is said once
// and the refused snapshot is not sent again until a change; a save meant for a file no longer open is dropped).
// API: window.hubBoxes (frozen). Box: {id, page, shape, geometry, number, kind "box"|"text", question, answer, hint, chart}.
//   boxes() -> a copy of the list (the live box objects); groupOf(number) -> the group's boxes; document() -> {id, key, …} | null
//   mode() -> "edit"|"study"|"off"; setMode(mode); settings() -> {open, outlines, beside, keyboard_with_edit, frame_tabs}
//   applySettings(values) (merged, the bar and layers repainted); postSetting(name, value) (merged, saved whole: store.settings)
//   stateOf(id) -> "hidden"|"asked"|"revealed"; allRevealed(); revealAll(); hideAll(); resetAsked(); keepOpen(on)
//   reveal(box|number), ask(box|number), hide(box|number): the group's state, the popover follows (opened at the box)
//   setGroup(number, value, {window}) -> bool: the states only, the open popover follows
//   openPopover(id, options), closePopover(), popoverId() -> id | null
//   editor() -> the hubBoxEdit instance (null before the page is ready); register(name, api) ("study", "tab")
//   layerOf(page) -> the primary layer element | null; layerInfo(page) -> {element, page, key, primary, dims, rotation} | null
//   pageView(page) -> PDF.js page view | null; elementsOf(id) -> NodeList of the box's elements in every pane
//   tool() -> "rect"|"ellipse"|"polygon"|"text"; setTool(name); several(); setSeveral(on)
//   editFields(id, {question, hint, answer, geometry, page}, {step}) -> Promise<box>: words go to every member of the group,
//     geometry and page (a move to another page) to the box only; one undo step unless step false. editQuestion(id, text) = editFields(id, {question})
//   createBox(page, {shape, geometry, kind, question, answer, number}) -> Promise<box> (the page shown; the editor's create step)
//   add(list) -> Promise<[id]> in list order: each {page, shape, geometry, kind, question, answer, hint, number?, chart?};
//     a given number is used exactly as given (items with one number form one group, joining a group of that number if any);
//     a missing number is a fresh group per item (never a number given in the list); one undo step; mode off -> study
//   setChart(id, data | null, {step}) -> Promise<{ok, chart, before}>: the chart stored and saved; no undo step unless step true
//   setAnswer(id, text) -> Promise<box> (editFields answer: replaces, one undo step)
//   select(id | [ids], how) (edit mode); selected() -> [ids] (the editor's selection; in study mode the popover's box)
//   split(id) -> Promise<box> (Ungroup: a fresh number, one step); join() (Group: the editor's join; a question box refused)
//   onBoxDrawn(fn(element, box, layerInfo)), onBoxCreated(fn(box)) (a box drawn or placed, not an undo), onChange(fn(box|null))
//   addFormTool(fn(box, container, "form")) (the Box window, below the fields); addPopoverTool(fn(box, container, state), {place})
//   say(text, kind, buttons) (hubViewer.say, buttons an optional list of elements); reload() -> Promise (state.load again)
//   sync (pemacs-boxsync.js): serial(), busy() (a save waiting or in flight, a drawing, the boxes not loaded),
//     merge(remote, serial) -> {differs, remote} | null (null: another file opened since serial())
// Reads: pemacsStore (state, settings, document), hubViewer, hubPanes, hubPages.ready, hubKeys, hubShapes, hubBoxOrder,
//   hubBoxHit, hubBoxEdit, hubRegion, hubTextLayout, hubBoxForm, hubBoxPopover, hubSheet (all at call time).
// Keys (hubKeys.on): boxes.edit, boxes.study, boxes.reveal, boxes.hide. createElement only; style-property writes only. ES2017.
(function () {
  "use strict";

  var STATES = ["hub-box-hidden", "hub-box-asked", "hub-box-revealed"], MODES = ["off", "edit", "study"], TOOLS = ["rect", "ellipse", "polygon", "text"];
  var WORDS = { question: 500, hint: 500, answer: 2000 }, KEPT = ["id", "page", "shape", "geometry", "number", "kind", "question", "answer", "hint", "chart"];
  var DEFAULTS = { open: "one", outlines: false, beside: false, keyboard_with_edit: false, frame_tabs: true };
  var MAX = 5000, SAVE_MS = 300, GONE = "Not saved: the box is gone.", SMALL = "Not saved: the shape is too small.";
  var UNLOADED = "Not made: the boxes did not load.";
  var file = blank(), byId = {}, colours = {}, graveyard = {}, base = null;   // base: the state the server acknowledged last
  var state = { loaded: false, mode: "off", tool: "rect", several: false, shift: false, states: new Map(), allRevealed: false, layers: new Map(),
    parked: false, editor: null, popoverId: null, keeps: 0, tapping: false, place: null, serial: 0, loads: 0, settings: Object.assign({}, DEFAULTS),
    loadedKey: null };
  // closing: the page went away (pagehide); refused: the text of the snapshot the store refused; said: the refusal said
  var saving = { timer: 0, flight: false, again: false, closing: false, refused: null, said: "" };
  var registered = { study: null, tab: null }, built = {}, started = false, listeners = { created: [], change: [], drawn: [] }, formTools = [];

  function hub() { return window.hubViewer || null; }
  function store() { return window.pemacsStore || null; }
  function shapes() { return window.hubShapes; }
  function popover() { return window.hubBoxPopover || null; }
  function order() { return window.hubBoxOrder || null; }
  function blank() { return { v: 1, next: 1, boxes: [], file: { beside: false } }; }
  function say(text, cls, actions) { var v = hub(); if (v) { v.say(text, cls || "", actions || []); } }
  function tell(list, value) { list.forEach(function (fn) { try { fn(value); } catch (error) { /* the others run */ } }); }
  function each(list, fn) { Array.prototype.forEach.call(list, fn); }
  function info(key) { return state.layers.get(String(key)) || null; }
  function text(value, max) { return (typeof value === "string" ? value : value === null || value === undefined ? "" : String(value)).slice(0, max); }
  function attempt(fn) { return new Promise(function (resolve) { resolve(fn()); }); }
  function groupOf(number) { return file.boxes.filter(function (b) { return b.number === Number(number); }); }
  function boxOf(element) { return element ? byId[Number(element.getAttribute("data-hub-box"))] || null : null; }
  function study() { return registered.study; }
  function refreshTab() { if (registered.tab) { registered.tab.refresh(); } }
  function openId() { return popover() && popover().isOpen() ? state.popoverId : null; }
  function sentence(why, lead) { var s = why && why.sentence ? String(why.sentence) : typeof why === "string" ? why : ""; return s.indexOf(lead) === 0 ? s : lead + (s ? ": " + s : "."); }

  // --- the file state and its saving ---------------------------------------------------------------------------
  function index() { byId = {}; file.boxes.forEach(function (b) { byId[b.id] = b; }); colours = shapes().colours(file.boxes); }
  function take(raw) {
    var s = raw && typeof raw === "object" ? raw : {}, top = 0;
    file = { v: 1, next: Math.max(1, Number(s.next) || 1), boxes: [], file: s.file && typeof s.file === "object" ? Object.assign({}, s.file) : { beside: false } };
    (Array.isArray(s.boxes) ? s.boxes : []).forEach(function (b) {
      if (!b || !(Number(b.id) >= 1) || !(Number(b.page) >= 1) || !b.geometry) { return; }
      var box = { id: Number(b.id), page: Number(b.page), shape: b.shape || "rect", geometry: b.geometry, number: Number(b.number) || 1,
        kind: b.kind === "text" ? "text" : "box", question: text(b.question, 500), answer: text(b.answer, 2000), hint: text(b.hint, 500), chart: b.chart || null };
      file.boxes.push(box); top = Math.max(top, box.id);
    });
    file.next = Math.max(file.next, top + 1); state.states.clear(); state.allRevealed = false; index();
  }
  function snapshot() {
    return { v: 1, next: file.next, file: file.file, boxes: file.boxes.map(function (b) { var o = {}; KEPT.forEach(function (k) { o[k] = b[k] === undefined ? null : b[k]; }); return o; }) };
  }
  function docKey() {             // the open file as the store names it: id and key
    var s = store(), d = s && s.document ? s.document() : null;
    return d ? String(d.id) + "|" + String(d.key) : null;
  }
  function flush(closing) {       // closing: the page is going away (pagehide): the save goes out with keepalive
    var s = store(), serial = state.loads, sent, text;
    saving.timer = 0; saving.closing = closing === true;
    if (!s || !state.loaded) { return; }
    if (docKey() !== state.loadedKey) { saving.again = false; return; }   // another file opened: these boxes are not its
    if (saving.flight) { saving.again = true; return; }                   // the in-flight completion sends the newest
    sent = snapshot(); text = JSON.stringify(sent);
    if (text === saving.refused) { saving.again = false; return; }        // refused as it stands: sent again after a change
    saving.flight = true;
    s.state.save(sent, saving.closing ? { keepalive: true } : null).then(function () {
      if (serial === state.loads) { saving.refused = null; saving.said = ""; base = JSON.parse(text); }
    }, function (why) {
      var words;
      if (serial !== state.loads) { return; }                             // a reply for a file no longer open
      if (why && why.code === "conflict") {
        saving.again = false; saving.refused = null; saving.said = "";
        merge(why.state, serial); say("The file changed elsewhere; both sets of boxes are kept.", "");
        return;
      }
      words = sentence(why, "Not saved");
      if (why && why.code === "refused") { saving.refused = text; }
      if (words !== saving.said) { saving.said = words; say(words, "refused"); }
    }).then(function () { saving.flight = false; if (saving.again) { saving.again = false; flush(saving.closing); } });
  }
  function schedule() { if (!state.loaded) { return; } window.clearTimeout(saving.timer); saving.timer = window.setTimeout(flush, SAVE_MS); }
  function changed(box, quiet) {      // every change: the index, the layers, the open window, the listeners, the save (not quiet)
    index(); refresh(); var id = formBoxId(); if (id !== null) { if (byId[id]) { fillForm(byId[id]); } else { closeForm(true); } }
    tell(listeners.change, box || null); if (quiet !== true) { schedule(); }
  }
  function load() {
    var s = store(), serial = (state.loads += 1), key = docKey();
    window.clearTimeout(saving.timer); saving.timer = 0; saving.again = false; saving.refused = null; saving.said = "";
    if (!s || !s.state) { return Promise.resolve(false); }
    return s.state.load().then(function (r) { if (serial === state.loads) { take(r ? r.state : null); base = JSON.parse(JSON.stringify(snapshot())); state.loadedKey = key; state.loaded = true; } return true; },
      function (why) { if (serial === state.loads) { take(null); state.loaded = false; say(sentence(why, "Not loaded"), "refused"); } return false; });
  }
  function reload() { return load().then(function (ok) { closePopover(); closeForm(); refresh(); tell(listeners.change, null); return ok; }); }
  // The server's newer state merged with the local edits (pemacsBoxSync.merge: base, the local snapshot, the server's);
  // the study states of kept boxes stay; remote changes clear the undo stack (no step points at a box that changed).
  function merge(remote, serial) {
    var sync = window.pemacsBoxSync, local = snapshot(), kept = new Map(state.states), all = state.allRevealed, theirs, got, e = state.editor;
    if (serial !== state.loads || !state.loaded) { return null; }
    take(remote); theirs = JSON.parse(JSON.stringify(snapshot()));
    got = sync && base ? sync.merge(base, local, theirs) : { state: theirs, differs: false, remote: true };
    take(got.state); base = theirs; state.allRevealed = all;
    kept.forEach(function (v, id) { if (byId[id]) { state.states.set(id, v); } });
    if (got.remote && e && e.clearSteps) { e.clearSteps(); }
    if (e && e.selected().some(function (id) { return !byId[id]; })) { e.select(e.selected().filter(function (id) { return byId[id]; })); }
    if (state.popoverId !== null && !byId[state.popoverId]) { closePopover(); }
    changed(null, !got.differs);                       // a merge that differs from the server's is saved
    if (got.remote && state.mode === "off" && file.boxes.length) { setMode("study"); }
    return { differs: got.differs, remote: got.remote };
  }

  // --- the boxes made, changed and removed in memory ---------------------------------------------------------------
  function freeNumber(reserved) { var used = {}, n = 1; file.boxes.forEach(function (b) { used[b.number] = true; }); while (used[n] || (reserved && reserved[n])) { n += 1; } return n; }
  function newId(want) { var id = want >= 1 && !byId[want] ? want : file.next; file.next = Math.max(file.next, id + 1); return id; }
  function geometryOf(shape, geometry) { var g = shapes().normalize(shape, geometry); if (!g) { throw SMALL; } return g; }
  function makeBox(v, reserved) {   // v: page, shape, geometry, number, kind, words, chart, restore_of
    var shape = shapes().SHAPES.indexOf(v.shape) !== -1 ? v.shape : "rect", page = Number(v.page), box;
    if (file.boxes.length >= MAX) { throw "Not made: a file holds at most 5,000 boxes."; }
    if (!(page >= 1)) { throw "Not made: no page."; }
    box = { id: newId(Number(v.restore_of) || 0), page: page, shape: shape, geometry: geometryOf(shape, v.geometry),
      number: Number(v.number) >= 1 ? Math.floor(Number(v.number)) : freeNumber(reserved), kind: v.kind === "text" ? "text" : "box",
      question: text(v.question, 500), answer: text(v.answer, 2000), hint: text(v.hint, 500), chart: v.chart || null };
    file.boxes.push(box); byId[box.id] = box; return box;
  }
  function removeBox(id) {
    var box = byId[id]; if (!box) { return null; }
    graveyard[id] = { chart: box.chart || null }; file.boxes = file.boxes.filter(function (b) { return b.id !== id; }); delete byId[id];
    state.states.delete(id); if (state.popoverId === id) { closePopover(); }
    return box;
  }
  function pageOf(key) { var li = info(key); return li ? li.page : Number(String(key).split(":").pop()); }
  function tallEnough(values, geometry) {   // a question box never shorter than its question band and two answer lines
    var e = window.hubTextLayout, li = null, need, h;
    state.layers.forEach(function (one) { if (one.page === Number(values.page) && one.primary) { li = one; } });
    if (!e || !li || !geometry || typeof geometry.h !== "number" || typeof geometry.w !== "number") { return geometry; }
    need = e.height(values.question || "", "", geometry.w, li.dims); h = Math.min(need, Math.max(geometry.h, Math.round((1 - geometry.t) * 10000) / 10000));
    return h > geometry.h ? Object.assign({}, geometry, { h: h }) : geometry;
  }
  var host = {
    root: function (key) { return info(key) ? info(key).element : null; },
    keyOf: function (el) { var l = el && el.closest ? el.closest(".hub-boxes") : null; return l ? l.getAttribute("data-hub-key") : null; },
    rotation: function (key) { return info(key) ? info(key).rotation : 0; },
    tool: function () { return state.tool === "text" ? "rect" : state.tool; },
    kind: function () { return state.tool === "text" ? "text" : "box"; },
    number: function () { return null; },
    several: function () { return state.several; },
    circle: function () { return state.tool === "ellipse" && state.shift; },   // Shift held while dragging an ellipse
    boxes: function (key) { var page = pageOf(key); return file.boxes.filter(function (b) { return b.page === page; }); },
    create: function (key, box, step) {
      return attempt(function () {
        var v = Object.assign({}, box, { page: pageOf(key), kind: box.kind || host.kind() }), made;
        if (box.restore_of && graveyard[box.restore_of]) { v.chart = graveyard[box.restore_of].chart; }
        if (v.kind === "text" && !box.restore_of) { v.geometry = tallEnough(v, box.geometry); }
        made = makeBox(v); changed(made); if (!step) { tell(listeners.created, made); }
        return made;
      });
    },
    update: function (id, patch) {
      return attempt(function () {
        var box = byId[Number(id)], p = patch || {};
        if (!box) { throw GONE; }
        if (p.geometry) { box.geometry = geometryOf(box.shape, box.kind === "text" ? tallEnough(Object.assign({}, box, p), p.geometry) : p.geometry); }
        else if (box.kind === "text" && "question" in p) { box.geometry = tallEnough(Object.assign({}, box, p), box.geometry); }
        Object.keys(WORDS).forEach(function (n) { if (n in p) { box[n] = text(p[n], WORDS[n]); } });
        if (Number(p.number) >= 1) { box.number = Math.floor(Number(p.number)); }
        if (Number(p.page) >= 1) { box.page = Math.floor(Number(p.page)); }
        if ("chart" in p) { box.chart = p.chart || null; }
        changed(box); return box;
      });
    },
    remove: function (id) { return attempt(function () { if (!removeBox(Number(id))) { throw GONE; } changed(null); return null; }); },
    onSelect: function (ids, how) {
      var box = ids.length ? byId[ids[ids.length - 1]] : null, phone = !!window.hubSheet && window.hubSheet.phone();
      if (!box) { closeForm(true); } else if (!phone || how === "drawn" || how === "again") { openForm(box, how === "drawn"); }
      if (registered.tab) { registered.tab.onSelect(ids); }
    },
    onCorners: function (n) { if (registered.tab) { registered.tab.onCorners(n); } },
    onChange: function () { /* update() has drawn and saved it */ },
    say: function (words, cls) { say(words, cls); }
  };

  // --- the layer of a page -----------------------------------------------------------------------------------------
  function rendered(pane, pageNumber, pageDiv, viewport) {
    var v = hub(), id = v ? v.id() : null, layer, key;
    if (!pageDiv || !viewport || !viewport.rawDims) { return; }
    if (pane.documentId !== null && pane.documentId !== undefined && id !== null && id !== undefined && String(pane.documentId) !== String(id)) { return; }
    layer = pageDiv.querySelector(":scope > .hub-boxes"); key = layer ? layer.getAttribute("data-hub-key") : null;
    if (!layer) {
      key = pane.kind === "app" ? String(pageNumber) : "r" + (state.serial += 1);
      layer = pageDiv.appendChild(document.createElement("div"));
      layer.className = "hub-boxes"; layer.setAttribute("data-hub-page", String(pageNumber)); layer.setAttribute("data-hub-key", key);
      layer.style.width = "round(down, var(--total-scale-factor) * " + viewport.rawDims.pageWidth + "px, var(--scale-round-x))";
      layer.style.height = "round(down, var(--total-scale-factor) * " + viewport.rawDims.pageHeight + "px, var(--scale-round-y))";
      layer.addEventListener("click", tapped);
      ["pointerdown", "pointermove", "pointerup"].forEach(function (name) { layer.addEventListener(name, function (event) { state.shift = !!event.shiftKey; }); });   // before the editor's
      state.layers.forEach(function (li, k) { if (!li.element.isConnected) { state.layers.delete(k); } });
      state.layers.set(key, { element: layer, page: pageNumber, key: key, primary: pane.kind === "app", dims: viewport.rawDims, rotation: 0 });
      if (pane.kind === "app" && state.editor) { state.editor.layer(layer, key); }
    }
    layer.setAttribute("data-main-rotation", String(viewport.rotation)); (info(key) || {}).rotation = viewport.rotation;
    drawLayer(key);
  }
  function studying(li) { return state.mode === "study" || (state.mode === "edit" && !li.primary); }
  function layerClasses(li) {
    var editing = state.mode === "edit" && li.primary, list = li.element.classList;
    list.toggle("hub-boxes-editing", editing); list.toggle("hub-box-edit", editing); list.toggle("hub-boxes-study", studying(li));
    list.toggle("hub-boxes-parked", state.parked); list.toggle("hub-boxes-outlines", state.settings.outlines === true);
  }
  function stateOf(id) { return state.states.get(Number(id)) || (state.allRevealed ? "revealed" : "hidden"); }
  function drawBox(li, box) {   // hubBoxOrder.boxElement: a mask with a hole per revealed overlapping box while studying
    var editor = state.editor, colour = (colours[box.page] || {})[box.number] || 1, size = groupOf(box.number).length, element, words;
    element = order() ? order().boxElement(box, file.boxes, stateOf, colour, size, studying(li)) : shapes().element(box, colour, size);
    if (!element) { return null; }
    if (studying(li)) {        // a mask shows no words; a question box keeps its question
      words = box.kind === "text" ? [".hub-box-hint"] : [".hub-box-hint", ".hub-box-question"];
      words.forEach(function (sel) { var s = element.querySelector(sel); if (s) { element.removeChild(s); } });
      element.classList.add("hub-box-" + stateOf(box.id));
    }
    shapes().place(element, box);
    if (editor && state.mode === "edit" && li.primary && editor.selected().indexOf(box.id) !== -1) { element.classList.add("hub-box-selected"); shapes().handles(element, box); }
    listeners.drawn.forEach(function (fn) { try { fn(element, box, li); } catch (error) { /* the others run */ } });
    return element;
  }
  function drawLayer(key) {
    var li = info(key);
    if (!li || !li.element.isConnected) { state.layers.delete(String(key)); return; }
    layerClasses(li); each(li.element.querySelectorAll(":scope > .hub-box"), function (old) { old.remove(); });
    if (state.mode === "off") { return; }
    file.boxes.filter(function (box) { return box.page === li.page; }).forEach(function (box) { var el = drawBox(li, box); if (el) { li.element.appendChild(el); } });
  }
  function drawAll() { Array.from(state.layers.keys()).forEach(drawLayer); }
  function refresh() { drawAll(); refreshTab(); }
  function redrawNear(list) {
    var ids = order() ? order().touched(list, file.boxes) : list.map(function (b) { return b.id; });
    ids.forEach(function (id) {
      var box = byId[Number(id)]; if (!box) { return; }
      each(elementsOf(id), function (old) { var li = info(old.parentNode.getAttribute("data-hub-key")), el = li ? drawBox(li, box) : null; if (!li) { return; } if (el) { old.parentNode.replaceChild(el, old); } else { old.remove(); } });
    });
  }
  function elementsOf(id) { return document.querySelectorAll('.hub-boxes > .hub-box[data-hub-box="' + Number(id) + '"]'); }
  function layerInfo(page) { var li = info(page); return li && li.element.isConnected ? li : null; }
  function layerOf(page) { var li = layerInfo(page); return li ? li.element : null; }
  function pageView(page) { var v = hub(), app = v ? v.app() : null; return app && app.pdfViewer ? app.pdfViewer.getPageView(page - 1) || null : null; }

  // --- the modes and the note tools ------------------------------------------------------------------------------
  function setMode(mode) {
    if (MODES.indexOf(mode) === -1 || !state.loaded) { return; }
    state.mode = mode; if (state.editor) { if (mode === "edit") { state.editor.enable(); } else { state.editor.disable(); } }
    if (mode !== "study") { closePopover(); state.states.clear(); state.allRevealed = false; if (study()) { study().clear(); } }
    if (mode !== "edit") { closeForm(); }
    if (window.hubChartBox && mode !== "edit") { window.hubChartBox.setTool(false); }
    refresh();
  }
  function toggleMode(mode) { if (!state.loaded) { return false; } setMode(state.mode === mode ? "off" : mode); return true; }
  function park(on) { state.parked = !!on; state.layers.forEach(layerClasses); refreshTab(); }
  function withBus(fn) {
    var v = hub(), app = v ? v.app() : null;
    if (!app || !app.initializedPromise) { document.addEventListener("webviewerloaded", function () { withBus(fn); }, { once: true }); return; }
    app.initializedPromise.then(function () { var bus = v.bus(); if (bus) { fn(bus, app); } });
  }

  // --- the study states: nothing stored -------------------------------------------------------------------------------
  function setGroup(number, value) {
    var members = groupOf(number);
    members.forEach(function (b) { state.states.set(b.id, value); each(elementsOf(b.id), function (el) { STATES.forEach(function (c) { el.classList.remove(c); }); el.classList.add("hub-box-" + value); }); });
    redrawNear(members);
  }
  function follow(number, value, options) {   // the exported setGroup: the open window follows as a tap would
    var members = groupOf(number), shown = openId(), at = members.filter(function (b) { return b.id === shown; })[0];
    if (!members.length || ["asked", "revealed", "hidden"].indexOf(value) === -1) { return false; }
    setGroup(number, value); if (value === "revealed" && study()) { study().revealed(number); }
    if (state.tapping || (options && options.window === false)) { return true; }
    if (value === "hidden") { if (at) { closePopover(); } } else if (at || (members[0] && state.keeps > 0)) { show(at || members[0], value, state.place); }
    return true;
  }
  function boxFor(x) { return x && typeof x === "object" ? byId[x.id] || x : groupOf(x)[0] || null; }
  function reveal(x) { var box = boxFor(x); if (!box) { return; } setGroup(box.number, "revealed"); show(box, "revealed"); if (study()) { study().revealed(box.number); } }
  function askBox(x) { var box = boxFor(x); if (!box) { return; } setGroup(box.number, "asked"); show(box, "asked"); }
  function hide(x) { var box = boxFor(x); if (!box) { return; } setGroup(box.number, "hidden"); if (openId() !== null && byId[openId()] && byId[openId()].number === box.number) { closePopover(); } }
  function tapped(event) {
    var layer = event.target.closest(".hub-boxes"), hit = window.hubBoxHit, element, box;
    element = layer && hit ? hit.smallestAt({ layer: layer, event: event, boxes: host.boxes(layer.getAttribute("data-hub-key")), find: function (id) { return byId[id] || null; } }) : event.target.closest(".hub-box");
    box = boxOf(element);
    if (!box || !element.closest(".hub-boxes-study")) { return; }
    if (study()) { state.tapping = true; try { study().tapped(box, event); } finally { state.tapping = false; } }
    else if (stateOf(box.id) === "revealed") { hide(box); } else { reveal(box); }
  }
  function revealAll() { state.allRevealed = true; file.boxes.forEach(function (b) { state.states.set(b.id, "revealed"); }); drawAll(); }
  function hideAll() { state.allRevealed = false; state.states.clear(); closePopover(); if (study()) { study().clear(); } drawAll(); }
  function show(box, value, options) {
    if (!popover()) { return; }
    if (options === undefined && openId() === box.id) { options = state.place; }
    state.popoverId = box.id; state.place = options || null; popover().open(box, value, options);
  }
  function closePopover() { var pop = popover(); state.popoverId = null; if (pop && pop.isOpen()) { pop.close(); } }

  // --- the words, the groups, the charts, the boxes from outside ---------------------------------------------------------
  function applyAll(map) { return Object.keys(map).reduce(function (w, id) { return w.then(function () { return host.update(Number(id), map[id]); }); }, Promise.resolve()); }
  function push(step) { if (state.editor) { state.editor.push(step); } }
  function editFields(id, fields, options) {
    var box = byId[Number(id)], f = fields || {}, words = Object.keys(WORDS).filter(function (n) { return n in f; }), after = {}, before = {};
    if (!box) { return Promise.resolve(null); }
    (words.length ? groupOf(box.number) : [box]).forEach(function (t) {
      var a = {}, b = {};
      words.forEach(function (n) { a[n] = text(f[n], WORDS[n]); b[n] = t[n] || ""; });
      if ((t.id === box.id && f.geometry) || (t.kind === "text" && "question" in a)) { b.geometry = t.geometry; }
      if (t.id === box.id && f.geometry) { a.geometry = f.geometry; }
      if (t.id === box.id && Number(f.page) >= 1 && Number(f.page) !== t.page) { a.page = Number(f.page); b.page = t.page; }
      if (Object.keys(a).length) { after[t.id] = a; before[t.id] = b; }
    });
    return applyAll(after).then(function () {
      if (!(options && options.step === false)) { push({ id: box.id, kind: f.geometry ? "resize" : "text", undo: function () { return applyAll(before); }, redo: function () { return applyAll(after); } }); }
      return byId[box.id] || null;
    });
  }
  function split(id) {
    var box = byId[Number(id)], from, to;
    if (!box || groupOf(box.number).length < 2) { return Promise.resolve(null); }
    from = box.number; to = freeNumber();
    var step = { id: box.id, undo: function () { return host.update(step.id, { number: from }); }, redo: function () { return host.update(step.id, { number: to }); } };
    return step.redo().then(function (stored) { push(step); return stored; }, function (why) { say(why, "refused"); return null; });
  }
  function join() {
    var e = state.editor, ids = e ? e.selected() : [];
    if (ids.some(function (i) { return byId[i] && byId[i].kind === "text"; })) { say("Not grouped: a question box stays alone.", "refused"); return false; }
    return !!e && e.join();
  }
  function createBox(page, values) {
    var li = layerInfo(page), v = values || {}, key;
    if (!state.loaded) { return Promise.reject(UNLOADED); }
    if (!li) { return Promise.reject("The page is not shown."); }
    key = li.key;
    return host.create(key, { shape: v.shape || "rect", geometry: v.geometry, question: v.question || "", hint: v.hint || "", answer: v.answer || "",
      kind: v.kind || "text", number: v.number || null }, false).then(function (stored) { if (state.editor) { state.editor.created(key, stored); } return stored; });
  }
  function add(list) {
    return attempt(function () {
      var items = Array.isArray(list) ? list : [], reserved = {}, made = [], ids;
      if (!state.loaded) { throw UNLOADED; }
      if (file.boxes.length + items.length > MAX) { throw "Not made: a file holds at most 5,000 boxes."; }
      items.forEach(function (v) { geometryOf(shapes().SHAPES.indexOf(v.shape) !== -1 ? v.shape : "rect", v.geometry); if (Number(v.number) >= 1) { reserved[Math.floor(Number(v.number))] = true; } });
      items.forEach(function (v) {
        var kind = v.kind === "text" ? "text" : "box";
        made.push(makeBox(Object.assign({}, v, { kind: kind, geometry: kind === "text" ? tallEnough(Object.assign({}, v), v.geometry) : v.geometry, restore_of: 0 }), reserved));
      });
      ids = made.map(function (b) { return b.id; });
      var copies = [], step = {
        undo: function () { return attempt(function () { copies = ids.map(function (i) { return Object.assign({}, byId[i]); }).filter(function (c) { return c.id; }); copies.forEach(function (c) { removeBox(c.id); }); changed(null); }); },
        redo: function () { return attempt(function () { copies.forEach(function (c) { makeBox(Object.assign({}, c, { restore_of: c.id })); }); changed(null); }); }
      };
      changed(null); push(step);
      if (state.mode === "off" && ids.length) { setMode("study"); }
      return ids;
    });
  }
  function setChart(id, data, options) {
    var box = byId[Number(id)], before, value;
    if (!box) { return Promise.reject(GONE); }
    before = box.chart || null; value = data === undefined || data === null ? null : JSON.parse(JSON.stringify(data));
    box.chart = value; changed(box);
    if (options && options.step) {
      var step = { id: box.id, kind: "chart" };
      step.undo = function () { return host.update(step.id, { chart: before }); }; step.redo = function () { return host.update(step.id, { chart: value }); };
      push(step);
    }
    return Promise.resolve({ ok: true, chart: value, before: before });
  }
  function applySettings(values) {
    Object.keys(values || {}).forEach(function (name) {
      var now = state.settings[name], v = values[name];
      state.settings[name] = typeof now === "boolean" ? (v === true || v === "on") : v;
    });
    refresh();
  }
  function postSetting(name, value) {
    var s = store(), whole = {}, one = {};
    one[name] = value; applySettings(one);
    Object.keys(DEFAULTS).forEach(function (k) { whole[k] = state.settings[k]; });
    if (s && s.settings) { s.settings.save(whole).then(null, function (why) { say(sentence(why, "Not saved"), "refused"); }); }
  }

  // --- the Box window (pemacs-box-window.js) ---------------------------------------------------------------------------
  var formHost = { editFields: editFields, push: push, split: split, tools: function () { return formTools; }, setChart: setChart,
    deselect: function () { if (state.editor) { state.editor.select([]); } }, deleteSelected: function () { if (state.editor) { state.editor.deleteSelected(); } } };
  var formBuilt = false;
  function form() { var f = window.hubBoxForm || null; if (f && !formBuilt) { formBuilt = true; f.build(formHost); } return f; }
  function formBoxId() { return formBuilt ? window.hubBoxForm.boxId() : null; }
  function fillForm(box) { if (form()) { form().fill(box); } }
  function openForm(box, focus) { if (form()) { form().open(box, focus); } }
  function closeForm(refocus) { if (formBuilt) { window.hubBoxForm.close(refocus); } }

  // --- the siblings and the start ------------------------------------------------------------------------------------------
  function build(kind) { var api = registered[kind]; if (api && !built[kind] && typeof api.build === "function") { built[kind] = true; api.build(); } }
  function register(kind, api) { if (api && Object.prototype.hasOwnProperty.call(registered, kind)) { registered[kind] = api; if (started) { build(kind); } } }
  function fn(list) { return function (f) { if (typeof f === "function") { list.push(f); } }; }
  window.hubBoxes = Object.freeze({
    boxes: function () { return file.boxes.slice(); }, groupOf: groupOf,
    document: function () { var s = store(); return state.loaded ? Object.assign({}, s && s.document ? s.document() : {}) : null; },
    mode: function () { return state.mode; }, setMode: setMode, settings: function () { return Object.assign({}, state.settings); },
    applySettings: applySettings, postSetting: postSetting,
    stateOf: stateOf, allRevealed: function () { return state.allRevealed; }, revealAll: revealAll, hideAll: hideAll,
    resetAsked: function () { if (study()) { study().resetAsked(); } },
    keepOpen: function (on) { state.keeps = Math.max(0, state.keeps + (on ? 1 : -1)); if (study()) { study().keepOpen(state.keeps > 0); } },
    reveal: reveal, ask: askBox, hide: hide, setGroup: follow,
    openPopover: function (id, options) { if (byId[id]) { show(byId[id], stateOf(id) === "revealed" ? "revealed" : "asked", options); } },
    closePopover: closePopover, popoverId: openId,
    editor: function () { return state.editor; }, register: register,
    layerOf: layerOf, layerInfo: layerInfo, pageView: pageView, elementsOf: elementsOf,
    tool: function () { return state.tool; },
    setTool: function (name) { if (TOOLS.indexOf(name) !== -1) { state.tool = name; if (name === "text" && window.hubChartBox) { window.hubChartBox.setTool(false); } refreshTab(); } },
    several: function () { return state.several; }, setSeveral: function (on) { state.several = !!on; refreshTab(); },
    editFields: editFields, editQuestion: function (id, words) { return editFields(id, { question: words }); },
    createBox: createBox, add: add, setChart: setChart,
    setAnswer: function (id, words) { return byId[Number(id)] ? editFields(id, { answer: words }) : Promise.reject(GONE); },
    select: function (ids, how) { if (state.editor && state.mode === "edit") { state.editor.select(Array.isArray(ids) ? ids : [ids], how); } },
    selected: function () { if (state.mode === "edit" && state.editor) { return state.editor.selected(); } return openId() !== null ? [openId()] : []; },
    split: split, join: join,
    onBoxDrawn: fn(listeners.drawn), onBoxCreated: fn(listeners.created), onChange: fn(listeners.change),
    addFormTool: function (f) { if (typeof f === "function") { formTools.push(f); if (formBoxId() !== null && byId[formBoxId()]) { fillForm(byId[formBoxId()]); } } },
    addPopoverTool: function (f, options) { if (popover()) { popover().addPopoverTool(f, options); } },
    say: function (words, kind, buttons) { say(words, kind, buttons); }, reload: reload,
    sync: Object.freeze({ serial: function () { return state.loads; }, merge: merge,
      busy: function () { return !state.loaded || !!saving.timer || saving.flight || saving.again || (!!state.editor && state.editor.isDrawing()); } })
  });
  if (window.hubKeys) {          // the pair is Reveal All and Hide All in study mode; nothing while off or editing
    window.hubKeys.on("boxes.edit", function () { return toggleMode("edit"); });
    window.hubKeys.on("boxes.study", function () { return toggleMode("study"); });
    window.hubKeys.on("boxes.reveal", function () { if (state.mode !== "study") { return false; } revealAll(); return true; });
    window.hubKeys.on("boxes.hide", function () { if (state.mode !== "study") { return false; } hideAll(); return true; });
  }
  if (window.hubPanes) { window.hubPanes.onPageRendered(rendered); }
  // The one window listener: a change still waiting for its save goes out when the page is left (persistence); with a
  // save in flight, its completion sends the newest snapshot with keepalive (never a second POST of the same rev).
  window.addEventListener("pagehide", function () { if (saving.timer || saving.again) { window.clearTimeout(saving.timer); flush(true); } });
  function keyed(fn, tries) {     // a local file's key comes a moment after documentloaded (pemacs-viewer.js)
    var s = store(), d = s && s.document ? s.document() : null;
    if (!d || d.key || tries >= 40) { fn(); } else { window.setTimeout(function () { keyed(fn, tries + 1); }, 50); }
  }
  function opened() {            // every document the viewer opens: its state loaded; boxes open in study mode, none off
    keyed(function () { load().then(function () { closePopover(); closeForm(); setMode(file.boxes.length ? "study" : "off"); tell(listeners.change, null); }); }, 0);
  }
  if (window.hubPages && store()) {
    window.hubPages.ready(function () {
      var s = store();
      state.editor = window.hubBoxEdit ? window.hubBoxEdit.attach(host) : null;
      if (state.editor) { state.layers.forEach(function (li) { if (li.primary && li.element.isConnected) { state.editor.layer(li.element, li.key); } }); }
      started = true; build("tab");
      if (s.settings) { s.settings.get().then(function (got) { applySettings(got || {}); }, function () { /* the defaults stay */ }); }
      withBus(function (bus, app) {
        bus.on("annotationeditormodechanged", function (event) { park(!!event && event.mode > 0); });
        park(!!app.pdfViewer && app.pdfViewer.annotationEditorMode > 0);
        bus.on("documentloaded", opened);
        if (app.pdfDocument) { opened(); }
      });
    });
  }
}());
