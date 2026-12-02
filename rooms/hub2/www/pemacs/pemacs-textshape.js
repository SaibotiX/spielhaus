// rooms/hub2/www/pemacs/pemacs-textshape.js — Keyboard mode's Edit Mode: a stored shape held under the cursor, grown or shrunk from its ends, moved, kept, put back or deleted.
// Growable is a rect of kind "box"; short status words.
// Shift+E (keyboard.edit) holds the newest shape under the centre of the cursor's word (hubBoxHit.boxesAt); again, the
// next older one there. A rect of kind "box" whose group's other rects on the page each cover the words of exactly one
// line, the lines exactly hubTextCursor.runs(first word, last word), is held with them (a box per line); any other shape
// alone. The point goes to the nearer end of the shape's words, the anchor to the other. A move (hubTextCursor.onMove):
// a shape held alone moves one edge (another line: the horizontal edge; the same line: the vertical one), a box per line
// is laid out again through hubTextCursor.layout(page, runs, false, {exclude: held ids}); the preview is
// div.hub-textshape-draft per planned rect. Enter keeps the plan (hubBoxes.editFields per box, trims first, new lines
// through the editor's drawFrom, lines past the plan deleted one at a time through the editor's selection and
// deleteSelected); Space then Enter moves the set by mark -> point (editFields {geometry, page}); Esc drops the mark,
// else puts the shape back; Delete (keyboard.delete) deletes the held or newest shape under the cursor; X
// (keyboard.exchange) swaps anchor and point, outside the Edit Mode the point and the mark.
// API window.hubTextShape (frozen): held() -> {ids, page, growable, moving} | null, hold() -> Promise<bool>, key(name) ->
// bool ("mark", "draw", "draw_one", "leave"), busy() -> bool, drop().
// Reads hubTextCursor, hubBoxes (boxes, groupOf, layerOf, elementsOf, editFields, editor, onChange, onBoxDrawn), hubBoxHit,
// hubShapes, hubKeys, hubViewer.say, hubTextCursorBar. Posts only through the host; stores nothing; no key listener. ES2017.

(function () {
  "use strict";
  if (!window.hubKeys || !window.hubTextCursor || !window.hubBoxes) { return; }

  var EPS = 0.0005, ASK_MS = 1500, HELD = "hub-box-held", DRAFT = "hub-textshape-draft";
  var NONE = "No shape under the cursor.", OWN_PAGE = "A shape grows on its own page.", NOTHING = "Nothing changed.";
  var HELD_WORD = "Shape held.", KEEP_FIRST = "Not moved: keep the new size first.", PUT_BACK = "Shape put back.";
  var MARK_FIRST = "Set the mark first.";
  // ids: the held boxes in reading order; page; perLine; growable; number (the group's); words: the held range; end:
  // "first" or "last", the end the point stands on; anchor, point: the two ends; plan: one geometry per held id (the
  // last layout's entries in `entries` for a box drawn per line); moving: the mark stands; seq: the newest move;
  // pending: {id, finish} while a delete waits; drafts: the preview's elements.
  // origin: the place of the first Shift+E; candidate: the id hold() took there (the cycle goes on from it).
  var st = { ids: [], page: 0, perLine: false, growable: false, number: null, words: [], end: "last", anchor: null, point: null,
    plan: [], entries: null, moving: false, busy: false, seq: 0, pending: null, drafts: [], origin: null, candidate: null };

  function cursor() { return window.hubTextCursor; }
  function host() { return window.hubBoxes; }
  function shapes() { return window.hubShapes; }
  function bar() { return window.hubTextCursorBar || null; }
  function say(text, cls) { window.hubViewer.say(text, cls || ""); }
  function at(page, line, word) { return { page: page, line: line, word: word }; }
  function same(a, b) { return !!a && !!b && a.page === b.page && a.line === b.line && a.word === b.word; }
  function before(a, b) { return a.page < b.page || (a.page === b.page && (a.line < b.line || (a.line === b.line && a.word <= b.word))); }
  function geometryOf(box) { return typeof box.geometry === "string" ? JSON.parse(box.geometry) : box.geometry; }
  function boxOf(id) { return host().boxes().filter(function (b) { return b.id === id; })[0] || null; }
  function pageBoxes(page) { return host().boxes().filter(function (b) { return Number(b.page) === page; }); }
  function keyOf(page) { var layer = host().layerOf(page); return layer ? layer.getAttribute("data-hub-key") || String(page) : String(page); }
  function near(a, b) {   // within EPS on every side
    var x = shapes().bounds(a), y = shapes().bounds(b);
    return Math.abs(x.l - y.l) <= EPS && Math.abs(x.t - y.t) <= EPS && Math.abs(x.w - y.w) <= EPS && Math.abs(x.h - y.h) <= EPS;
  }
  function union(rects) {
    var l = Infinity, t = Infinity, r = -Infinity, b = -Infinity;
    rects.forEach(function (x) { l = Math.min(l, x.l); t = Math.min(t, x.t); r = Math.max(r, x.l + x.w); b = Math.max(b, x.t + x.h); });
    return { l: l, t: t, w: r - l, h: b - t };
  }
  function count(n, verb) { return n + (n === 1 ? " box " : " boxes ") + verb + "."; }

  // --- the held set: the words inside a shape, the per-line test ------------------------------------------
  // The positions of the page's words whose rectangle's centre lies inside the box, in reading order (skipped lines
  // passed over; a line whose band lies clear of the box's bounds is not measured).
  function wordsIn(page, model, box) {
    var s = shapes(), probe = { shape: box.shape, geometry: geometryOf(box) }, b = s.bounds(probe.geometry), out = [];
    model.lines.forEach(function (e, li) {
      var top = 1 - (e.y + e.h) / model.height, h = e.h / model.height;
      if (e.skip === true || top > b.t + b.h || top + h < b.t) { return; }
      e.words.forEach(function (w, wi) {
        var r = cursor().rectOf(at(page, li, wi));
        if (r && s.contains(probe, r.l + r.w / 2, r.t + r.h / 2, 0)) { out.push(at(page, li, wi)); }
      });
    });
    return out;
  }
  // The set Shift+E holds for a candidate (Delete outside the Edit Mode takes the same): {ids, words, perLine, number}.
  function setOf(candidate, page, model) {
    var words = wordsIn(page, model, candidate), alone = { ids: [candidate.id], words: words, perLine: false, number: candidate.number }, lines = [], all = [], lined = [];
    if ((candidate.kind || "box") !== "box" || candidate.shape !== "rect") { return alone; }
    var members = host().groupOf(candidate.number).filter(function (b) { return Number(b.page) === page; });
    if (members.length < 2 || members.some(function (b) { return (b.kind || "box") !== "box" || b.shape !== "rect"; })) { return alone; }
    for (var k = 0; k < members.length; k += 1) {
      var ws = members[k].id === candidate.id ? words : wordsIn(page, model, members[k]);
      if (!ws.length || ws.some(function (w) { return w.line !== ws[0].line; }) || lines.indexOf(ws[0].line) !== -1) { return alone; }
      lines.push(ws[0].line); all = all.concat(ws); lined.push({ id: members[k].id, line: ws[0].line });
    }
    all.sort(function (a, b) { return before(a, b) ? -1 : 1; });
    var runLines = cursor().runs(all[0], all[all.length - 1]).filter(function (r) { return r.page === page; }).map(function (r) { return r.line; });
    if (runLines.length !== lines.length || runLines.some(function (l) { return lines.indexOf(l) === -1; })) { return alone; }
    lined.sort(function (a, b) { return a.line - b.line; });
    return { ids: lined.map(function (m) { return m.id; }), words: all, perLine: true, number: candidate.number };
  }
  // The candidates under the centre of the cursor's word, newest first (null without a position or a layer).
  function candidates(p) {
    var c = cursor(), rect = p ? c.rectOf(p) : null, layer = p ? host().layerOf(p.page) : null;
    if (!rect || !layer || !window.hubBoxHit) { return []; }
    return window.hubBoxHit.boxesAt({ layer: layer, point: [rect.l + rect.w / 2, rect.t + rect.h / 2], boxes: pageBoxes(p.page) });
  }

  // --- the preview and the held classes --------------------------------------------------------------
  function clearDrafts() { st.drafts.forEach(function (node) { node.remove(); }); st.drafts = []; }
  function drawDrafts(page, geometries) {
    var layer = host().layerOf(page);
    clearDrafts();
    if (!layer) { return; }
    geometries.forEach(function (g) {
      var node = document.createElement("div");
      node.className = DRAFT; shapes().place(node, { geometry: g });
      st.drafts.push(layer.appendChild(node));
    });
  }
  function markHeld(on) {
    var h = host(), layer = h.layerOf(st.page);
    st.ids.forEach(function (id) {
      var nodes = typeof h.elementsOf === "function" ? Array.prototype.slice.call(h.elementsOf(id) || [])
        : layer ? Array.prototype.slice.call(layer.querySelectorAll('.hub-box[data-hub-box="' + Number(id) + '"]')) : [];
      nodes.forEach(function (node) { node.classList.toggle(HELD, on); });
    });
  }
  function stored() { return st.ids.map(function (id) { var box = boxOf(id); return box ? geometryOf(box) : null; }); }
  function held() { return st.ids.length ? { ids: st.ids.slice(), page: st.page, growable: st.growable, moving: st.moving } : null; }
  function busy() { return st.busy; }
  function drop() {   // the preview put back, the shape let go, nothing posted; the mark Space set for Moving goes too
    if (!st.ids.length) { return; }
    if (st.moving) { cursor().setMark(null); }
    markHeld(false); clearDrafts();
    st.ids = []; st.words = []; st.plan = []; st.entries = null; st.moving = false; st.anchor = null; st.point = null;
    if (bar()) { bar().held(false); }
  }

  // --- holding ------------------------------------------------------------------------------------------------
  function take(set, p, id) {
    var words = set.words.length ? set.words : [p], first = words[0], last = words[words.length - 1], box = boxOf(set.ids[0]);
    var k = words.map(function (w) { return same(w, p); }).indexOf(true), nearFirst = k === -1 ? before(p, words[Math.floor(words.length / 2)]) : k < words.length / 2;
    st.ids = set.ids.slice(); st.page = p.page; st.perLine = set.perLine; st.number = set.number; st.words = words; st.origin = p; st.candidate = id;
    st.growable = !!box && (box.kind || "box") === "box" && box.shape === "rect";
    st.end = nearFirst ? "first" : "last"; st.point = nearFirst ? first : last; st.anchor = nearFirst ? last : first;
    st.plan = stored(); st.entries = null; st.moving = false; st.seq += 1;
    markHeld(true); drawDrafts(st.page, st.plan);
    if (bar()) { bar().held(true); }
    return cursor().place(st.point, false).then(function () { say(HELD_WORD); return true; });
  }
  function hold() {   // the cycle reads the place of the first Shift+E (take moved the point to the shape's nearer end)
    var c = cursor(), p = !c.isOn() ? null : st.ids.length && st.origin ? st.origin : c.position(), list = p ? candidates(p) : [], next = list[0] || null, k;
    if (!p) { return Promise.resolve(false); }
    if (st.ids.length) {
      k = list.map(function (b) { return b.id; }).indexOf(st.candidate);   // a box drawn per line held through a later line
      if (k === -1) { k = list.map(function (b) { return st.ids.indexOf(b.id) !== -1; }).indexOf(true); }
      next = k === -1 ? next : list[(k + 1) % list.length];
      drop();
    }
    if (!next) { say(NONE); return Promise.resolve(true); }
    return c.modelOf(p.page).then(function (model) { return take(setOf(next, p.page, model), p, next.id); });
  }

  // --- the ends model: one edge of a shape held alone, the lines of a box drawn per line ---------------------
  function growAlone(prev, p) {
    var c = cursor(), seq = st.seq;
    c.layout(st.page, [{ page: p.page, line: p.line, from: p.word, to: p.word }], true, { exclude: st.ids }).then(function (entries) {
      var r = entries.length ? entries[0].rect : null, g = st.plan[0], n = g ? Object.assign({}, g) : null, last = st.end === "last";
      if (seq !== st.seq || !r || !n || st.moving) { return; }
      if (p.line !== prev.line) { if (last) { n.h = r.t + r.h - g.t; } else { n.h = g.t + g.h - r.t; n.t = r.t; } }
      else if (last) { n.w = r.l + r.w - g.l; } else { n.w = g.l + g.w - r.l; n.l = r.l; }
      if (!shapes().normalize("rect", n)) { return; }   // an edge is never moved past the opposite one
      st.plan = [n]; drawDrafts(st.page, st.plan);
    }, function () { /* the page did not render: the plan stays */ });
  }
  function growLines(p) {
    var c = cursor(), seq = st.seq, runs = c.runs(st.anchor, p).filter(function (r) { return r.page === st.page; });
    c.layout(st.page, runs, false, { exclude: st.ids }).then(function (entries) {
      if (seq !== st.seq || st.moving || !entries.length) { return; }   // an answer after a newer move, or none, is dropped
      st.entries = entries; st.plan = entries.map(function (e) { return e.rect; }); drawDrafts(st.page, st.plan);
    }, function () { /* the plan stays */ });
  }
  // The offset mark → point (each word's top-left in its own page's fractions) and the held set shifted by it, the
  // whole set clamped so its union stays on the page (one shift for all); null without the two rectangles.
  function shiftedSet(p) {
    var c = cursor(), m = c.mark(), a = m ? c.rectOf(m) : null, b = p ? c.rectOf(p) : null, s = shapes();
    if (!a || !b) { return null; }
    var list = stored().map(function (g) { return s.shifted(g, b.l - a.l, b.t - a.t); }), u = union(list.map(s.bounds));
    var ox = u.l < 0 ? -u.l : u.l + u.w > 1 ? 1 - u.l - u.w : 0, oy = u.t < 0 ? -u.t : u.t + u.h > 1 ? 1 - u.t - u.h : 0;
    return list.map(function (g) { return s.shifted(g, ox, oy); });
  }
  function moved(p) {   // the cursor's mover: its body in its own try/catch (the cursor's setPoint runs the movers bare)
    try {
      if (p === null) { drop(); return; }
      if (!st.ids.length || st.busy) { return; }
      if (st.moving) { st.seq += 1; var set = shiftedSet(p); if (set) { drawDrafts(p.page, set); } return; }
      if (p.page !== st.page) { say(OWN_PAGE); cursor().place(st.point, false); return; }
      if (same(p, st.point)) { return; }
      var prev = st.point; st.point = p; st.seq += 1;
      if (!st.growable) { return; }
      if (st.perLine) { growLines(p); } else { growAlone(prev, p); }
    } catch (error) { /* a fault here never stops the cursor */ }
  }

  // --- the posts: every job a function answering a Promise, refused by a rejection -------------
  function edit(id, fields) { return function () { return host().editFields(id, fields).then(function (box) { if (!box) { throw ""; } return true; }); }; }
  function create(key, geometry, number) {   // an added line of a box drawn per line: the group's number, no selection
    return function () { return host().editor().drawFrom(key, "rect", geometry, { number: number, kind: "box", select: false }).then(function () { return true; }); };
  }
  function gone(id) { return !host().boxes().some(function (b) { return b.id === id; }); }
  // A delete through the editor's selection: done when the id leaves boxes() (read on each onChange), refused when
  // #hubStatus changes with a sentence while the id is still there; else ASK_MS after the call the id's presence
  // decides. An id already gone counts as deleted at once.
  function remove(id) {
    return function () {
      var h = host(), status;
      if (gone(id)) { return Promise.resolve(true); }   // already deleted (Ctrl+Z, another hand): the editor would step nothing
      if (!document.getElementById("hubStatus")) { window.hubViewer.say(""); }   // made lazily by the first say
      status = document.getElementById("hubStatus");
      return new Promise(function (resolve, reject) {
        var observer = null;
        function finish(ok) {
          if (!st.pending || st.pending.id !== id) { return; }
          st.pending = null; if (observer) { observer.disconnect(); }
          if (ok) { resolve(true); } else { reject(""); }
        }
        function look() {   // one microtask later: the host's own sentence may come right before its forget
          Promise.resolve().then(function () {
            if (!st.pending || st.pending.id !== id) { return; }
            if (gone(id)) { finish(true); return; }
            if (status && status.textContent !== "") { finish(false); }
          });
        }
        st.pending = { id: id, finish: finish };
        if (status && window.MutationObserver) {
          observer = new MutationObserver(look); observer.observe(status, { childList: true, characterData: true, subtree: true });
        }
        h.editor().select([id], "tap");
        if (!h.editor().deleteSelected()) { finish(false); return; }
        Promise.resolve().then(function () { if (gone(id)) { finish(true); } });
        window.setTimeout(function () { finish(gone(id)); }, ASK_MS);   // the delete happened or it did not
      });
    };
  }
  function run(jobs) {   // the jobs one at a time; {done, refused, why}
    var done = 0;
    return jobs.reduce(function (work, job) { return work.then(function () { return job().then(function () { done += 1; }); }); }, Promise.resolve())
      .then(function () { return { done: done, refused: false, why: "" }; }, function (why) { return { done: done, refused: true, why: typeof why === "string" ? why : "" }; });
  }
  function told(result, total, verb) {   // the count, or the posts done of the posts planned after the host's sentence
    if (!result.refused) { say(count(result.done, verb)); return; }
    say("Not saved: " + result.done + " of " + total + " boxes " + verb + "." + (result.why ? " " + result.why : ""), "refused");
  }
  function changed() {   // the plan against the stored shape: a rectangle off by more than EPS, a line added or dropped
    var before = stored();
    if (st.perLine && st.entries === null) { return false; }
    if (st.plan.length !== before.length) { return true; }
    return st.plan.some(function (g, k) { return !before[k] || !near(g, before[k]); });
  }
  function fieldsOf(box, geometry) { return { geometry: geometry }; }
  function finished(result, total, verb) { told(result, total, verb); st.busy = false; drop(); cursor().focusLayer(); }
  function keep() {   // Enter without a mark
    var s = shapes(), key = keyOf(st.page), ids = st.ids.slice(), jobs = [], box = boxOf(ids[0]);
    if (!box || !changed()) { say(NOTHING); drop(); return; }
    if (!st.perLine) {
      jobs.push(edit(box.id, fieldsOf(box, s.normalize(box.shape, st.plan[0]))));
    } else {
      st.entries.forEach(function (e, k) {
        var g = s.normalize("rect", e.rect), own = k < ids.length ? boxOf(ids[k]) : null;
        e.trims.forEach(function (t) { jobs.push(edit(t.id, { geometry: s.normalize("rect", t.rect) })); });
        if (!g) { return; }
        if (k < ids.length) { if (own && !near(g, geometryOf(own))) { jobs.push(edit(own.id, fieldsOf(own, g))); } }
        else { jobs.push(create(key, g, st.number)); }
      });
      ids.slice(st.entries.length).forEach(function (id) { jobs.push(remove(id)); });
    }
    st.busy = true;
    run(jobs).then(function (result) { finished(result, jobs.length, "changed"); });
  }
  function move() {   // Enter with a mark: the shifted set posted per held box, in id order
    var s = shapes(), c = cursor(), p = c.position(), set = p ? shiftedSet(p) : null, ids = st.ids.slice().sort(function (a, b) { return a - b; }), jobs = [];
    if (!set) { say(NOTHING); c.setMark(null); drop(); return; }
    ids.forEach(function (id) {
      var box = boxOf(id), k = st.ids.indexOf(id), fields = box ? fieldsOf(box, s.normalize(box.shape, set[k])) : null;
      if (!fields || !fields.geometry) { return; }
      if (Number(box.page) !== p.page) { fields.page = p.page; }
      jobs.push(edit(id, fields));
    });
    st.busy = true;
    run(jobs).then(function (result) { c.setMark(null); finished(result, jobs.length, "moved"); });
  }

  // --- the offers: the cursor asks before its own mark, draw, draw_one and leave handlers --------------
  function key(name) {
    var c = cursor(), p = c.position();
    if (!st.ids.length || !c.isOn()) { return false; }
    if (st.busy) { return true; }
    if (name === "mark") {
      if (st.moving) { if (p && c.setMark(p)) { st.seq += 1; drawDrafts(p.page, shiftedSet(p) || stored()); } return true; }
      if (changed()) { say(KEEP_FIRST, "refused"); return true; }
      if (p && c.setMark(p)) { st.moving = true; st.seq += 1; drawDrafts(st.page, stored()); }
      return true;
    }
    if (name === "draw" || name === "draw_one") { if (st.moving) { move(); } else { keep(); } return true; }
    if (name === "leave") {
      if (st.moving) { c.setMark(null); st.moving = false; st.seq += 1; drawDrafts(st.page, st.plan); return true; }
      drop(); say(PUT_BACK); return true;
    }
    return false;
  }

  // --- Delete Shape and Other End ---------------------------------------------------------------------
  function deleteAll(ids) {   // one at a time, each pending; a refusal ends the run
    st.pending = { id: null, finish: function () {} };
    return run(ids.map(remove)).then(function () { st.pending = null; });
  }
  function deleteShape() {
    var c = cursor(), p = c.isOn() ? c.position() : null, ids, list;
    if (!p) { return false; }
    if (st.pending || st.busy) { return true; }   // a delete waits or a keep or move runs
    if (st.ids.length) { ids = st.ids.slice(); drop(); deleteAll(ids); return true; }
    list = candidates(p);
    if (!list.length) { return false; }   // the layer's own Delete then deletes the selection
    st.pending = { id: null, finish: function () {} };
    c.modelOf(p.page).then(function (model) { return deleteAll(setOf(list[0], p.page, model).ids); }, function () { st.pending = null; })
      .catch(function () { st.pending = null; });   // a fault in setOf or deleteAll never leaves the placeholder standing
    return true;
  }
  function exchange() {
    var c = cursor(), p = c.isOn() ? c.position() : null, m = c.mark(), a;
    if (!p) { return false; }
    if (st.busy || st.pending) { return true; }
    if (st.moving) { return true; }   // Moving keeps its offset, the preview unchanged
    if (st.ids.length) {
      a = st.anchor; st.anchor = st.point; st.point = a; st.end = st.end === "last" ? "first" : "last"; st.seq += 1;
      c.place(a, true); return true;
    }
    if (!m) { say(MARK_FIRST, "refused"); return true; }
    c.setMark(p); c.place(m, true); return true;
  }

  // --- the listeners and the keys ---------------------------------------------------------------------------------
  cursor().onMove(moved);
  host().onChange(function (box) {
    if (st.pending && st.pending.id !== null && gone(st.pending.id)) { st.pending.finish(true); }
    if (st.busy || !st.ids.length) { return; }   // changed by another hand, or deleted (the host tells null then)
    if ((box && st.ids.indexOf(box.id) !== -1) || st.ids.some(gone)) { drop(); }
  });
  host().onBoxDrawn(function (element, box) { if (box && st.ids.indexOf(box.id) !== -1 && element && element.classList) { element.classList.add(HELD); } });
  if (window.MutationObserver) {
    new MutationObserver(function () { if (document.documentElement.getAttribute("data-hub-mode") !== "keyboard") { drop(); } })
      .observe(document.documentElement, { attributes: true, attributeFilter: ["data-hub-mode"] });
  }
  window.hubKeys.on("keyboard.edit", function () { if (!cursor().isOn()) { return false; } if (!st.busy && !st.pending) { hold(); } return true; });
  window.hubKeys.on("keyboard.delete", deleteShape);
  window.hubKeys.on("keyboard.exchange", exchange);

  window.hubTextShape = Object.freeze({ held: held, hold: hold, key: key, busy: busy, drop: drop });
}());
