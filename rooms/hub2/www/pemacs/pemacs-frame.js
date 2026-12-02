// rooms/hub2/www/pemacs/pemacs-frame.js — the one window frame of the viewer page.
// window.hubFrame (frozen): open(name, options) -> the root section.hub-panel[data-hub-panel=<name>] (a name not in
//   hubFrameKinds.KNOWN is said and thrown); options {kind: dock | float | anchored | layer, title, mount, onClose,
//   beforeClose(answer), anchor, side, stored, width, float: {w}, closeOutside, esc, cover, alone};
//   close(name) -> Promise<bool>, isOpen, dock(name, edge), float, place, layout, setLayout, list,
//   raise, select, shown, top, KNOWN, head(options), line(root, text, refused), bind(module), bindTabs(module).
// z-order: docked 10, floats 12 up, the layer 1050, anchored 1100 up. Keys and pastes stop at a root (bubble).
// Reads at call time: hubFramePlaces, hubFrameTabs, hubFrameKinds, hubPanelDrag, hubSheet, hubViewer.say.
// No storage, no fetch; createElement and textContent only; ES2017.

(function () {
  "use strict";

  var EDGES = ["left", "right", "bottom"];
  var KINDS = ["dock", "float", "anchored"];
  var SIDES = ["below", "above", "left", "right", "top-left", "top-right", "bottom-left",
    "bottom-right", "fixed"];
  var Z_FLOAT = 12, Z_ANCHORED = 1100, WIDTH = 320;
  var PERCENT_MAX = 95;                        // an anchored place's x and y (layout.py's ANCHOR_MAX)

  // The state the three scripts share: pemacs-frame-places.js through bind(), pemacs-frame-tabs.js through bindTabs().
  var S = { records: {}, places: {}, painted: {}, moved: {}, shown: null, stack: [],
    order: 0, slid: false, raise: raise, close: close, follow: follow };
  var module = null, tabsModule = null;     // window.hubFramePlaces and window.hubFrameTabs once they bound themselves
  var pending = 0;       // a requestAnimationFrame of the anchored follow

  function places() { return module || window.hubFramePlaces; }
  function kinds() { return window.hubFrameKinds; }
  function tabs() { return window.hubFrameTabs; }
  function byId(id) { return document.getElementById(id); }
  function host() { return byId("mainContainer") || document.body; }
  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function where(record) { return places().where(record); }
  function shownPlace(name) { return places().shownPlace(name); }
  function openRecords() { return module ? places().openRecords() : []; }
  function refresh() { places().refresh(); }
  function say(text, kind) { window.hubViewer.say(text, kind); }
  // An anchored window and a layer never dock or float.
  function pinned(record) { return record.kind === "anchored" || record.kind === "layer"; }

  // --- the z-order ----------------------------------------------------------------------

  // Floats count from 12, anchored windows from 1100, each in the order of the last press; a
  // float opened while an anchored window was open (record.above) counts with the anchored ones.
  function raise(name) {
    var floats = 0, anchored = 0;
    if (name) {
      S.stack = S.stack.filter(function (other) { return other !== name; }).concat([name]);
    }
    S.stack.forEach(function (other) {
      var record = S.records[other], kind = where(record);
      if (kind === "float" && !record.above) {
        floats += 1;
        record.root.style.zIndex = String(Z_FLOAT + floats - 1);
      } else if (kind === "anchored" || kind === "float") {
        anchored += 1;
        record.root.style.zIndex = String(Z_ANCHORED + anchored - 1);
      }
    });
  }

  // --- the moves ------------------------------------------------------------------------

  // The open window other than `name` docked on `edge`, or null.
  function holder(edge, name) {
    return openRecords().filter(function (record) {
      var place = shownPlace(record.name);
      return record.name !== name && !!place && place.place === "dock"
        && place.edge === edge && (!tabs() || tabs().hostOf(record.name) === record.name);   // a group's host holds its edge
    })[0] || null;
  }
  function dockDefault(name) {
    var place = places().defaultPlace(name);
    return place.place === "dock" ? place : { place: "dock", edge: "right", size: 25 };
  }
  // The dock place a window takes when docked again: its last one, else its default.
  function lastDock(name) {
    var record = S.records[name], place = (record && record.lastDock) || dockDefault(name);
    return { place: "dock", edge: place.edge, size: place.size };
  }

  function toDock(name, edge) {
    var record = S.records[name];
    if (!record || !record.open || EDGES.indexOf(edge) === -1 || pinned(record)) { return; }
    // The displaced window takes the moved one's place (where a head drag tore it off).
    var other = holder(edge, name);
    var before = record.tornFrom || shownPlace(name);
    record.tornFrom = null;
    if (other) {
      S.places[other.name] = before && !(before.place === "dock" && before.edge === edge)
        ? JSON.parse(JSON.stringify(before)) : places().floatDefault();
      say("A window moved to make room.");
    }
    S.places[name] = { place: "dock", edge: edge, size: lastDock(name).size };
    refresh();
  }
  function toFloat(name) {
    var record = S.records[name];
    if (!record || !record.open || pinned(record)) { return; }
    S.places[name] = places().floatDefault();
    raise(name);
    refresh();
  }
  // A name of the letters, digits and dashes that is in KNOWN, else said and thrown.
  function check(name) { kinds().check(name); }

  // The place a kind asks for on open: the stored one of that kind, else its default.
  function kindPlace(record, kind) {
    var name = record.name, place = places().clean(S.places[name], name);
    if (place && place.place === "anchored") { place = null; }
    if (kind === "dock" && !(place && place.place === "dock")) { return lastDock(name); }
    if (kind === "float" && !(place && place.place === "float")) { return places().floatDefault(); }
    return place || dockDefault(name);
  }

  // The box moved off every other window's head, then as whole percent.
  function nudged(record, left, top) {
    var root = record.root;
    return places().clearHeads({ left: left, top: top, width: root.offsetWidth,
      height: root.offsetHeight }, places().heads(record.name));
  }
  function percent(px, base) { return Math.round(px * 100 / Math.max(1, base)); }

  // --- the hooks of pemacs-paneldrag.js (its header names them) -----------------------------

  function hooks(record) {
    var name = record.name;
    function limits() {
      var place = shownPlace(name);
      return places().limits(place && place.place === "dock" ? place.edge : "right");
    }
    // The end of a user's gesture: posted, unless the window's place is this page's only.
    function settle(work) {
      if (record.stored === false) { S.moved[name] = true; work(); } else { places().gesture(name, work); }
    }
    return {
      // An anchored window is dragged by its head like a float; it never docks (no zones).
      place: function () {
        var kind = where(record), place = shownPlace(name), dock = kind === "dock";
        if (kind === "anchored") { return { place: "float", edge: null, size: null, anchored: true }; }
        return { place: kind, edge: dock ? place.edge : null, size: !dock ? null
          : places().dockPx(place.edge, place.size) * 100 / limits().base };
      },
      limits: limits,
      setSize: function (percentage) {
        var place = shownPlace(name);
        if (where(record) === "dock") {
          places().setVar(place.edge, places().dockPx(place.edge, percentage));
        }
      },
      // A docked window floats; the dock place it leaves is what toDock gives a displaced one.
      tear: function (left, top, w, h) {
        if (where(record) === "dock") {
          record.tornFrom = JSON.parse(JSON.stringify(shownPlace(name)));
          S.places[name] = places().clean({ place: "float", w: w, h: h,
            x: percent(left, window.innerWidth), y: percent(top, window.innerHeight) });
          raise(name);
          refresh();
        }
      },
      dockTo: function (edge) { toDock(name, edge); },
      // The end of a gesture: the shown place's size or box snaps to whole percent, is saved.
      done: function (change) {
        var kind = where(record), wide = window.innerWidth, high = window.innerHeight, spot;
        if (kind === "anchored") {
          if (change.left === undefined) { return; }
          spot = nudged(record, change.left, change.top);
          S.places[name] = { place: "anchored", x: clamp(percent(spot.left, wide), 0, PERCENT_MAX),
            y: clamp(percent(spot.top, high), 0, PERCENT_MAX) };
          record.moved = true;
          if (record.stored) { places().gesture(name, refresh); } else { S.moved[name] = true; refresh(); }
          return;
        }
        var place = JSON.parse(JSON.stringify(shownPlace(name))), changed = true;
        if (change.size !== undefined && place.place === "dock") {
          place.size = clamp(Math.round(change.size), 10, 60);
        } else if (change.left !== undefined && place.place === "float") {
          spot = nudged(record, change.left, change.top);
          place.x = percent(spot.left, wide);
          place.y = percent(spot.top, high);
        } else if (change.width !== undefined && place.place === "float") {
          place.w = Math.min(percent(change.width, wide), 100 - place.x);
          place.h = Math.min(percent(change.height, high), 100 - place.y);
        } else { changed = false; }
        if (changed) { S.places[name] = place; }
        record.tornFrom = null;
        settle(refresh);
      },
      choose: function (value) {
        if (value === "reset") {
          places().resetLayout();
        } else if (value === "float") {
          settle(function () { toFloat(name); });
        } else if (EDGES.indexOf(value) !== -1) {
          settle(function () { toDock(name, value); });
        }
        if (record.open) { places().apply(); }
      },
      toggleHeight: function () { record.full = !record.full; places().apply(); },
      show: function () { S.shown = name; places().apply(); },
      close: function () { close(name); }
    };
  }

  // --- building, opening, closing -------------------------------------------------------

  function setTitle(record, text) {
    record.title = text;
    if (record.parts.heading) { record.parts.heading.textContent = text; }
    record.root.setAttribute("aria-label", text);
  }

  function blank(name) {
    return { name: name, title: name, root: null, mount: null, onClose: null,
      beforeClose: null, open: false, seq: 0, full: false, lastDock: null,
      tornFrom: null, kind: null, anchor: null, side: "below", stored: null, width: WIDTH,
      closeOutside: true, esc: true, moved: false, closing: false, watched: false, above: false,
      cover: null, parts: null };
  }
  function build(name) {
    var root = document.createElement("section"), made = blank(name);
    made.root = root;
    root.className = "hub-panel";
    root.setAttribute("data-hub-panel", name);
    root.setAttribute("tabindex", "-1");
    root.setAttribute("role", "region");
    made.parts = window.hubPanelDrag.attach(root, tabs() ? tabs().route(made, hooks(made)) : hooks(made));
    setTitle(made, name);
    kinds().stopKeys(root);
    root.addEventListener("pointerdown", function () {
      if (/^(float|anchored)$/.test(where(made))) { raise(name); }
    }, true);
    S.records[name] = made;
    return made;
  }

  // An anchored window beside an element follows the page's scroll and its own content's
  // growth until its head is dragged, and a layer follows its cover; one paint per frame.
  function follows(record) {
    return record.kind === "layer" || (record.kind === "anchored" && !record.moved && where(record) === "anchored");
  }
  function follow() {
    if (pending) { return; }
    pending = window.requestAnimationFrame(function () {
      pending = 0;
      if (openRecords().some(follows)) { places().apply(); }
    });
  }
  function watch(record) {
    if (record.watched || typeof window.ResizeObserver !== "function") { return; }
    record.watched = true; new window.ResizeObserver(follow).observe(record.root);
  }
  // The kind layer keeps its record on its mount (no root, no head, no place of its own).
  function openLayer(name, given) {
    var made = S.records[name] || blank(name);
    S.records[name] = made;
    kinds().openLayer(made, given, { host: host(), state: S, refresh: refresh, follow: follow });
    return made.root;
  }

  function open(name, options) {
    var given = options || {};
    check(name);
    var known = S.records[name], layer = known ? known.kind === "layer" : given.kind === "layer";
    if (layer) { return openLayer(name, given); }   // a built name never changes its kind
    var record = known || build(name);
    if (KINDS.indexOf(given.kind) !== -1) { record.kind = given.kind; }
    if (typeof given.title === "string" && given.title) { setTitle(record, given.title); }
    if (typeof given.onClose === "function") { record.onClose = given.onClose; }
    if (typeof given.beforeClose === "function") { record.beforeClose = given.beforeClose; }
    if (given.anchor !== undefined) { record.anchor = given.anchor; }
    if (SIDES.indexOf(given.side) !== -1) { record.side = given.side; }
    if (typeof given.stored === "boolean") { record.stored = given.stored; }
    if (typeof given.closeOutside === "boolean") { record.closeOutside = given.closeOutside; }
    if (typeof given.esc === "boolean") { record.esc = given.esc; }
    if (typeof given.width === "number" && isFinite(given.width) && given.width > 0) {
      record.width = Math.round(given.width);
    }
    // A new mount element replaces the one before (one call per box memo).
    if (given.mount && given.mount.nodeType === 1 && given.mount !== record.mount) {
      var body = record.parts.body, old = record.mount;
      if (old && old.parentNode === body) { body.replaceChild(given.mount, old); } else { body.appendChild(given.mount); }
      record.mount = given.mount;
    }
    if (record.kind === "anchored") {
      watch(record);
    } else if (!record.open || KINDS.indexOf(given.kind) !== -1) {
      // An edge another window holds makes it float in apply(); its own place stays.
      var kept = places().clean(S.places[name], name), w = given.float && typeof given.float.w === "number" ? given.float.w : null;
      S.places[name] = kindPlace(record, given.kind);     // a float's first width in percent (given.float.w, the occlusion editor's 60) until a place is kept
      if (record.kind === "float" && w !== null && !(kept && kept.place === "float")) { S.places[name].w = Math.max(10, Math.min(95, Math.round(w))); }
    }
    var fresh = !record.open;
    if (fresh && record.kind === "float") {       // opened over an anchored window, it lies above it
      record.above = openRecords().some(function (other) {
        return other !== record && where(other) === "anchored";
      });
    }
    if (fresh) { record.open = true; record.seq = S.order += 1; host().appendChild(record.root); }
    S.shown = name;
    if (tabs()) { tabs().opened(record, fresh, given.alone === true); }
    refresh();
    // Only a fresh opening takes the focus: a second open (a re-place) leaves it where it is.
    if (fresh && !(record.mount && record.mount.contains(document.activeElement))) {
      record.root.focus({ preventScroll: true });
    }
    return record.root;
  }

  // The one close path: the window goes, the layout is painted again, onClose runs, the
  // document takes the focus back when nothing else holds it (a field the user moved to, or
  // Find that the Settings button opened, keeps it).
  function finish(record) {
    record.open = record.above = false;
    if (record.root.parentNode) { record.root.parentNode.removeChild(record.root); }
    record.parts.paint(null);      // also ends a drag: no drop zone, no dragging class left
    if (window.hubSheet) { window.hubSheet.paint(record.root, record.parts, null); }
    if (tabs()) { tabs().closed(record); }
    refresh();
    try {
      if (record.onClose) { record.onClose(); }
    } finally {
      var container = byId("viewerContainer"), active = document.activeElement;
      if (container && (!active || active === document.body || record.root.contains(active))) { container.focus(); }
    }
  }

  function close(name) {
    var record = S.records[name];
    if (!record || !record.open || record.closing) { return Promise.resolve(false); }
    if (typeof record.beforeClose !== "function") {
      finish(record);                 // onClose has run before this returns
      return Promise.resolve(true);
    }
    record.closing = true;
    return new Promise(function (resolve) {
      var answered = false;
      function answer(yes) {
        if (answered) { return; }
        answered = true;
        record.closing = false;
        if (yes !== true || !record.open) { resolve(false); return; }
        finish(record);
        resolve(true);
      }
      if (tabs()) { tabs().select(name); }      // a hidden member's question is seen
      try { record.beforeClose(answer); } catch (error) { answer(true); }   // a broken question never keeps it open
    });
  }

  function placeOf(name) {
    var record = S.records[name], kind = where(record), out = { kind: kind };
    var place = record ? shownPlace(name) : null, spot = S.painted[name] || {};
    if (place && kind === "dock") { out.edge = place.edge; out.size = place.size; }
    if (place && kind === "float") { out.x = place.x; out.y = place.y; out.w = place.w; out.h = place.h; }
    if (kind === "anchored") { out.x = spot.x; out.y = spot.y; out.moved = !!record.moved; }
    return out;
  }

  window.hubFrame = Object.freeze({
    open: open,
    close: close,
    isOpen: function (name) { return !!S.records[name] && S.records[name].open; },
    dock: function (name, edge) { if (S.records[name]) { toDock(name, edge || lastDock(name).edge); } },
    float: toFloat,
    place: placeOf,
    layout: function () { return places().layout(); },
    setLayout: function (object) { places().adopt(object, false); },
    list: function () { return openRecords().map(function (record) { return record.name; }); },
    raise: raise,
    select: function (name) {      // without the tabs script: an open float or anchored window raised
      var r = S.records[name], open = !!r && r.open;
      if (!tabs() && open && /^(float|anchored)$/.test(where(r))) { raise(name); }
      return tabs() ? tabs().select(name) : open;
    },
    shown: function (name) { var r = S.records[name]; return !!r && r.open && !r.root.hidden; },
    top: function () { return places().barHeight(); },
    get KNOWN() { return kinds().KNOWN; },
    head: function (options) { return kinds().head(options); },
    line: function (root, text, refused) { return kinds().line(root, text, refused); },
    bind: function (given) { module = given; return S; },
    bindTabs: function (given) { tabsModule = given; return S; }
  });

}());
