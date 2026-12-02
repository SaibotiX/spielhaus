// rooms/hub2/www/pemacs/pemacs-boxsync.js — the boxes Claude changes on the server, merged live into the open file.
// merge(base, local, remote) -> {state, differs, remote, renamed}: pure (no page elements; the three states are not changed), by box
//   id against base (the state the server acknowledged last): a box unchanged here takes the server's form (or goes when
//   the server deleted it); one changed here keeps the local form (kept when the server deleted it); one deleted here
//   stays deleted; one new here is kept, with a fresh id from the highest `next` when the server holds another new box
//   under its id, and a fresh group number when its group number is one a new server box took; one new on the server is
//   added. Order: the server's, then the boxes only here. `file` like a box; `next` the highest. differs: the merge is
//   not the server's state (it needs a save); remote: the server's state is not base (the undo stack is cleared).
// The poll (hub backend, the whole file, the page visible): GET …/pemacs/rev (pemacsStore.state.remote) every 4 s while
//   the AI window is open (active(true), pemacs-terminal.js), once when the page becomes visible or takes the focus, and
//   once when the window opens. A rev other than the store's loads the state (pemacsStore.state.load) and hands it to
//   hubBoxes.sync.merge. Nothing runs while a save waits or is in flight, a box is drawn or a field has the focus (the
//   next tick tries again). A version above the one shown (hubViewer.base(); without one, the first version asked),
//   seen twice in a row: the notice "The AI saved version N of
//   this PDF." with "Load it" (the viewer at that version and the page shown; with unsaved notes it refuses instead).
// window.pemacsBoxSync (frozen): merge, active(on), check(). Reads pemacsStore, hubBoxes.sync, hubViewer at call time.
// Listeners: visibilitychange on document, focus on window (no key listener). createElement only; ES2017.
(function () {
  "use strict";

  var POLL_MS = 4000, FOCUS_MS = 1000;
  var st = { timer: 0, retry: 0, open: false, asking: false, last: 0, seen: null, pending: null, told: 0 };

  // --- the merge ---------------------------------------------------------------------------------------------------
  function isObject(value) { return !!value && typeof value === "object" && !Array.isArray(value); }
  function has(map, key) { return Object.prototype.hasOwnProperty.call(map, key); }
  function same(a, b) {         // deep equality; key order does not count
    var keys;
    if (a === b) { return true; }
    if (Array.isArray(a)) { return Array.isArray(b) && a.length === b.length && a.every(function (x, i) { return same(x, b[i]); }); }
    if (!isObject(a) || !isObject(b)) { return false; }
    keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every(function (k) { return has(b, k) && same(a[k], b[k]); });
  }
  function list(state) { return isObject(state) && Array.isArray(state.boxes) ? state.boxes.filter(isObject) : []; }
  function byId(boxes) { var out = {}; boxes.forEach(function (b) { out[b.id] = b; }); return out; }
  function top(values) { return values.reduce(function (m, v) { return Number(v) > m ? Number(v) : m; }, 0); }

  function merge(base, local, remote) {
    var bList = list(base), lList = list(local), rList = list(remote), B = byId(bList), L = byId(lList), R = byId(rList);
    var out = [], clash = {}, ours = [], taken = {}, held = {}, renumber = {}, renamed = 0, next, number, file;
    rList.forEach(function (r) {
      if (!has(L, r.id)) { if (!has(B, r.id)) { out.push(r); taken[r.number] = true; } return; }   // new there; deleted here
      if (!has(B, r.id)) {                                     // new on both sides under one id: the server's keeps it
        out.push(r); taken[r.number] = true; if (!same(L[r.id], r)) { clash[r.id] = true; }
        return;
      }
      out.push(same(L[r.id], B[r.id]) ? r : L[r.id]);
    });
    lList.forEach(function (l) {
      if (has(R, l.id) && !clash[l.id]) { return; }
      if (!has(R, l.id) && has(B, l.id) && same(l, B[l.id])) { return; }        // deleted there, untouched here
      if (!has(B, l.id)) { ours.push(l); }
      out.push(clash[l.id] ? Object.assign({}, l, { id: 0 }) : l);
    });
    bList.forEach(function (b) { held[b.number] = true; });
    number = top(out.map(function (b) { return b.number; }));
    ours.forEach(function (l) {                               // a new local group whose number a new server box took
      if (taken[l.number] && !held[l.number] && !has(renumber, l.number)) { renumber[l.number] = (number += 1); }
    });
    next = Math.max(top([isObject(base) ? base.next : 0, isObject(local) ? local.next : 0, isObject(remote) ? remote.next : 0]),
      top(bList.concat(lList, rList).map(function (b) { return b.id; })) + 1, 1);
    out = out.map(function (b) {
      var fresh = b.id === 0, moved = ours.indexOf(b) !== -1 || fresh ? has(renumber, b.number) : false, c;
      if (!fresh && !moved) { return b; }
      c = Object.assign({}, b);
      if (fresh) { c.id = next; next += 1; renamed += 1; }
      if (moved) { c.number = renumber[b.number]; }
      return c;
    });
    file = isObject(local) && isObject(base) && !same(local.file, base.file) ? local.file : isObject(remote) ? remote.file : undefined;
    return {
      state: { v: 1, next: next, file: isObject(file) ? Object.assign({}, file) : { beside: false }, boxes: out },
      differs: !same(out, rList) || !same(file, isObject(remote) ? remote.file : undefined),
      remote: !same(rList, bList) || !same(isObject(remote) ? remote.file : undefined, isObject(base) ? base.file : undefined),
      renamed: renamed
    };
  }

  // --- the poll ----------------------------------------------------------------------------------------------------
  function store() { return window.pemacsStore || null; }
  function sync() { var b = window.hubBoxes; return b && b.sync ? b.sync : null; }
  function viewer() { return window.hubViewer || null; }
  function usable() {
    var s = store(), v = viewer();
    return !!s && s.backend() === "hub" && !!v && v.range() === null && v.id() !== null && !!sync();
  }
  function typing() {           // a field of the page has the focus (the terminal's iframe is no field here)
    var a = document.activeElement, tag = a ? String(a.tagName).toUpperCase() : "";
    return !!a && (a.isContentEditable === true || tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT");
  }
  function later() {            // once more after a while when no interval runs
    if (st.timer || st.retry) { return; }
    st.retry = window.setTimeout(function () { st.retry = 0; check(); }, POLL_MS);
  }
  function loadButton(version) {
    var v = viewer(), button = document.createElement("button");
    button.type = "button"; button.id = "hubLoadVersion"; button.className = "hub-action"; button.textContent = "Load it";
    button.addEventListener("click", function () {
      var a = v.app(), page = a && a.page ? Number(a.page) : null, address;
      if (v.unsaved()) { v.say("Not loaded: save your notes first, then load version " + version + ".", "refused", [button]); return; }
      address = v.address(version, page);
      if (address) { window.location.assign(address); }
    });
    return button;
  }
  function version(n) {
    var v = viewer(), shown = v ? v.base() : null, floor;
    if (!(n >= 1) || !v) { return; }
    if (st.seen === null) { st.seen = n; }                  // no version in the address: the first one asked stands for it
    floor = Math.max(st.told, typeof shown === "number" ? shown : st.seen);
    if (n <= floor) { st.pending = null; return; }
    if (st.pending !== n) { st.pending = n; return; }       // seen twice: no notice for the viewer's own Save in between
    st.told = n; st.pending = null;
    v.say("The AI saved version " + n + " of this PDF.", "", [loadButton(n)]);
  }
  function check() {
    var s = store(), y = sync(), serial;
    if (st.asking || !usable() || document.visibilityState !== "visible") { return; }
    if (y.busy() || typing()) { later(); return; }
    st.asking = true; st.last = Date.now(); serial = y.serial();
    s.state.remote().then(function (got) {
      version(got.version);
      if (got.rev === s.state.rev()) { return null; }
      if (y.busy() || typing() || serial !== y.serial()) { later(); return null; }
      return s.state.load().then(function (r) { if (r && r.state && typeof r.state === "object") { y.merge(r.state, serial); } });
    }).then(null, function () { return null; }).then(function () { st.asking = false; });
  }
  function run() {              // the interval while the window is open and the page visible
    var on = st.open && document.visibilityState === "visible";
    if (on && !st.timer) { st.timer = window.setInterval(check, POLL_MS); }
    if (!on && st.timer) { window.clearInterval(st.timer); st.timer = 0; }
  }
  function active(on) {
    st.open = on === true;
    run();
    if (st.open) { check(); }
  }
  document.addEventListener("visibilitychange", function () { run(); if (document.visibilityState === "visible") { check(); } });
  window.addEventListener("focus", function () { if (Date.now() - st.last >= FOCUS_MS) { check(); } });

  window.pemacsBoxSync = Object.freeze({ merge: merge, active: active, check: check });
}());
