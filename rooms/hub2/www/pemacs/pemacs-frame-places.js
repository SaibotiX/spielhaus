// rooms/hub2/www/pemacs/pemacs-frame-places.js — where every window of the frame goes, and the kept layout.
// The layout is read and saved through pemacsStore.layout.panels.
// window.hubFramePlaces (frozen): clean(place, name), defaultPlace(name), floatDefault(), apply(), refresh(),
//   relayout(), setVar(edge, px), where(record), shownPlace(name), openRecords(), layout() ({v: 1, panels}),
//   adopt(object, late), resetLayout(), gesture(name, work), anchoredBox, clearHeads, heads, documentArea, limits,
//   dockPx, barHeight, sidebarWidth.
// A gesture saves layout() through store.layout.panels.save (one in flight, the next waits, a failure said once);
//   the saved layout (store.layout.panels.get) is adopted when it comes, not after Reset Layout.
// Binds through hubFrame.bind at load. Reads hubPanelDrag.measure, hubSheet, hubFrameTabs, hubFrameKinds, hubBar,
//   hubViewer. Style-property writes only; ES2017.

(function () {
  "use strict";

  var EDGES = ["left", "right", "bottom"];
  var STORED = /^[a-z]{1,20}$/;                // layout.py's NAME: the names the hub keeps
  var NEVER = /^(pages|barmore|gear)$/;        // never kept: the File menu and the bar's windows
  var NAME = /^[a-z][a-z0-9]{0,19}$/;
  var MAX_PANELS = 16;                         // layout.py's MAX_PANELS
  var PERCENT_MAX = 95, GAP = 8, EDGE = 16, HEAD = 44, DOC_MIN = 320;
  var FLOAT_DEFAULT = { place: "float", x: 60, y: 15, w: 35, h: 60 };
  var DEFAULTS = { popover: { place: "anchored" } };
  var OTHER = { place: "dock", edge: "right", size: 25 };
  var OPPOSITE = { below: "above", above: "below", left: "right", right: "left" };
  var DOCK_VARS = { left: "--hub-dock-left", right: "--hub-dock-right",
    bottom: "--hub-dock-bottom" };
  var NOT_SAVED = "The window's place was not saved; it stays until you close the file.";

  var S = null;          // the frame's state (hubFrame.bind, at the end)
  var posting = { busy: false, queued: null, told: false };
  // Posts wait for the saved layout (store.layout.panels.get, arrived() below); Reset layout skips its late adopt.
  var hold = { ready: false, owed: null, reset: false };

  function copy(place) { return JSON.parse(JSON.stringify(place)); }
  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function whole(n) { return typeof n === "number" && isFinite(n) ? Math.round(n) : NaN; }
  function kinds() { return window.hubFrameKinds; }
  function isLayer(record) { return !!record && record.kind === "layer"; }
  function phone() { return !!window.hubSheet && window.hubSheet.phone(); }
  function measure() { return window.hubPanelDrag.measure; }
  function limits(edge) { return measure().limits(edge); }
  function dockPx(edge, percent) { return measure().dockPx(edge, percent); }
  function sidebarWidth() { return measure().sidebarWidth(); }
  function barHeight() {     // hubBar.top() once measured, else the toolbar's own box
    var top = window.hubBar && typeof window.hubBar.top === "function" ? window.hubBar.top() : 0;
    return top > 0 ? top : measure().barHeight();
  }
  function say(text, kind) { window.hubViewer.say(text, kind); }
  function defaultPlace(name) { return copy(DEFAULTS[name] || OTHER); }
  function floatDefault() { return copy(FLOAT_DEFAULT); }

  // --- the shape of a place -------------------------------------------------------------

  function clean(place, name) {
    if (!place || typeof place !== "object" || place.place === "layer") { return null; }
    if (typeof name === "string" && NEVER.test(name)) { return null; }
    if (place.place === "dock") {
      var size = whole(place.size);
      return EDGES.indexOf(place.edge) === -1 || isNaN(size) ? null
        : { place: "dock", edge: place.edge, size: clamp(size, 10, 60) };
    }
    if (place.place === "anchored") {
      var ax = whole(place.x), ay = whole(place.y);
      return isNaN(ax + ay) ? null
        : { place: "anchored", x: clamp(ax, 0, PERCENT_MAX), y: clamp(ay, 0, PERCENT_MAX) };
    }
    var w = clamp(whole(place.w), 15, 90), h = clamp(whole(place.h), 15, 90);
    var x = whole(place.x), y = whole(place.y);
    return place.place !== "float" || isNaN(w + h + x + y) ? null
      : { place: "float", x: clamp(x, 0, 100 - w), y: clamp(y, 0, 100 - h), w: w, h: h };
  }

  // --- where each window is -------------------------------------------------------------

  function openRecords() {
    return Object.keys(S.records).map(function (name) { return S.records[name]; })
      .filter(function (record) { return record.open; })
      .sort(function (a, b) { return a.seq - b.seq; });
  }
  function shownPlace(name) { return S.painted[name] || S.places[name]; }
  // "dock", "float", "anchored", "layer", "sheet" or "closed".
  function where(record) {
    if (!record || !record.open) { return "closed"; }
    if (isLayer(record)) { return "layer"; }
    if (phone()) { return "sheet"; }
    var place = shownPlace(record.name);
    return place && place.place ? place.place : record.kind === "anchored" ? "anchored" : "dock";
  }
  // The user's chosen dock or float place of a window, else its default.
  function chosen(name) {
    var place = clean(S.places[name]);
    if (!place || place.place === "anchored") { place = defaultPlace(name); }
    return place.place === "anchored" ? copy(OTHER) : place;
  }

  function relayout() {
    var bus = window.hubViewer.bus();
    if (bus) { bus.dispatch("resize", { source: window }); }
  }
  function refresh() { apply(); relayout(); }

  // S.slid: a dock variable changed, so #viewerContainer may slide (pemacs-frame.js listens).
  function setVar(edge, px) {
    var style = document.documentElement.style, now = px === null ? "" : px + "px";
    S.slid = S.slid || style.getPropertyValue(DOCK_VARS[edge]) !== now;
    return px === null ? style.removeProperty(DOCK_VARS[edge])
      : style.setProperty(DOCK_VARS[edge], now);
  }

  // --- the geometry: the document area, the heads, the anchored box -----------------------

  function documentArea() {
    var style = window.getComputedStyle(document.documentElement);
    function px(name) {
      var value = parseFloat(style.getPropertyValue(name));
      return isFinite(value) ? value : 0;
    }
    return { left: px("--hub-dock-left") + sidebarWidth(), top: barHeight(),
      right: window.innerWidth - px("--hub-dock-right"),
      bottom: window.innerHeight - px("--hub-dock-bottom") };
  }
  // The 44 px head bands a window painted as `except` keeps clear: every docked
  // window's head and, of the floats, those below it in the z stack (every float for an
  // anchored window or without `except`); never an anchored window's head.
  function heads(except) {
    var self = S.records[except], level = self && where(self) === "float"
      ? S.stack.indexOf(except) : Infinity;
    return openRecords().filter(function (record) {
      if (record.name === except || record.root.hidden || !record.root.isConnected) { return false; }
      var kind = where(record), at = S.stack.indexOf(record.name);
      return kind === "dock" || (kind === "float" && at !== -1 && at < level);
    }).map(function (record) {
      var box = record.parts.head.getBoundingClientRect();
      return { left: box.left, top: box.top, right: box.right,
        bottom: Math.max(box.bottom, box.top + HEAD) };
    });
  }
  // Pure: the top moves below the lowest head the box would cover (again while it still covers
  // one), then the box is clamped into `area` (the document area when none is given); a head the
  // clamp pulled it back over puts the box above that head when that fits in the area.
  function clearHeads(box, heads, area) {
    var zone = area || documentArea(), left = box.left, top = box.top, moved = true, rounds = 0;
    function covers(head) {
      return left < head.right && left + box.width > head.left && top < head.bottom
        && top + box.height > head.top;
    }
    while (moved && rounds < 8) {
      moved = false;
      rounds += 1;
      heads.forEach(function (head) {
        if (covers(head)) { top = Math.max(top, head.bottom); moved = true; }
      });
    }
    left = clamp(left, zone.left, Math.max(zone.left, zone.right - box.width));
    top = clamp(top, zone.top, Math.max(zone.top, zone.bottom - box.height));
    heads.forEach(function (head) {
      if (covers(head) && head.top - box.height >= zone.top) { top = head.top - box.height; }
    });
    return { left: Math.round(left), top: Math.round(top) };
  }

  function at(side, r, w, h) {
    if (side === "above") { return { left: r.left, top: r.top - GAP - h }; }
    if (side === "left") { return { left: r.left - GAP - w, top: r.top }; }
    if (side === "right") { return { left: r.right + GAP, top: r.top }; }
    return { left: r.left, top: r.bottom + GAP };
  }
  function room(side, p, w, h) {
    if (side === "above") { return p.top >= barHeight(); }
    if (side === "left") { return p.left >= 0; }
    if (side === "right") { return p.left + w <= window.innerWidth; }
    return p.top + h <= window.innerHeight;
  }
  // The popover's arithmetic: the stored percent first; a window corner at 16 px; else
  // beside the anchor on `side`, the opposite side when there is no room, then below.
  function anchoredBox(rect, side, width, height, stored) {
    var wide = window.innerWidth, high = window.innerHeight, spot = null;
    if (stored && typeof stored.x === "number" && typeof stored.y === "number") {
      spot = { left: stored.x * wide / 100, top: stored.y * high / 100 };
    } else if (/^(top|bottom)-(left|right)$/.test(side)) {
      spot = { left: /left$/.test(side) ? EDGE : wide - EDGE - width,
        top: /^top/.test(side) ? EDGE : high - EDGE - height };
    } else {
      var r = rect || { left: EDGE, top: EDGE, right: EDGE, bottom: EDGE };
      var first = OPPOSITE[side] ? side : "below";
      [first, OPPOSITE[first], "below"].some(function (s) {
        var q = at(s, r, width, height);
        if (!room(s, q, width, height)) { return false; }
        spot = q;
        return true;
      });
      spot = spot || at(first, r, width, height);
    }
    return { left: Math.round(clamp(spot.left, 0, Math.max(0, wide - width))),
      top: Math.round(clamp(spot.top, 0, Math.max(0, high - height))) };
  }
  function anchorRect(anchor) {
    if (anchor instanceof window.Element) {
      return anchor.isConnected ? anchor.getBoundingClientRect() : null;
    }
    return anchor && typeof anchor === "object" && typeof anchor.left === "number" ? anchor : null;
  }
  // An anchored window's box in px: the width is written first so its height can be read; the
  // stored place counts once the user dragged it here or asked for it (stored: true).
  function anchoredSpot(record) {
    var name = record.name, width = record.width, root = record.root;
    root.style.width = width + "px";
    var height = root.offsetHeight;
    var kept = S.places[name];
    kept = kept && kept.place === "anchored" && (record.moved || record.stored) ? clean(kept) : null;
    var box = anchoredBox(anchorRect(record.anchor), record.side, width, height, kept);
    var spot = clearHeads({ left: box.left, top: box.top, width: width, height: height },
      heads(name));
    S.painted[name] = { place: "anchored", x: Math.round(spot.left * 100 / window.innerWidth),
      y: Math.round(spot.top * 100 / window.innerHeight) };
    return { left: spot.left, top: spot.top, width: width };
  }
  function floatBox(record, place) {
    var wide = window.innerWidth, high = window.innerHeight;
    var box = { left: place.x * wide / 100, top: Math.max(barHeight(), place.y * high / 100),
      width: place.w * wide / 100, height: place.h * high / 100 };
    var spot = clearHeads(box, heads(record.name));
    box.left = spot.left;
    box.top = spot.top;
    return box;
  }

  // --- painting ----------------------------------------------------------------------------

  // The phone's tab bar holds one tab per sheet while two or more windows are open.
  function paint(record, kind, sheets) {
    var place = shownPlace(record.name), range = kind === "dock" ? limits(place.edge) : null;
    var tabbed = kind === "sheet" && sheets.length > 1;
    if ((kind === "float" || kind === "anchored") && S.stack.indexOf(record.name) === -1) {
      S.stack.push(record.name);
    }
    record.parts.paint({ kind: kind, edge: place && place.edge,
      value: !place || place.place === "anchored" ? "right" : place.place === "dock" ? place.edge : "float",
      box: kind === "float" ? floatBox(record, place) : kind === "anchored" ? anchoredSpot(record) : null,
      range: !range ? null : { min: range.min, max: range.max,
        now: Math.round(dockPx(place.edge, place.size) * 100 / range.base) } });
    if (window.hubSheet) {
      window.hubSheet.paint(record.root, record.parts, kind !== "sheet" ? null : {
        full: record.full, title: record.title, hidden: tabbed && S.shown !== record.name,
        tab: !tabbed ? null : { index: sheets.indexOf(record), count: sheets.length,
          selected: S.shown === record.name } });
    }
  }

  // Paints every open window: one docked window per edge (the one opened first keeps it), the
  // side rule (the one opened last floats; an open views manager counts), the sheets and their
  // tabs, the anchored windows, the dock variables (on the phone --hub-dock-bottom is the half
  // sheet). Fallbacks go into S.painted only; S.places keeps the user's choice.
  function apply() {
    var all = openRecords(), small = phone(), held = {};
    var tabs = window.hubFrameTabs && !small ? window.hubFrameTabs : null;   // the groups: hosts hold the edges
    var list = all.filter(function (record) { return !isLayer(record); });
    var sizes = { left: null, right: null, bottom: null };
    S.painted = {};
    // A layer covers its element's box, computer and phone alike; it holds no place.
    all.filter(isLayer).forEach(function (record) {
      S.painted[record.name] = { place: "layer" };
      record.parts.paint({ kind: "layer", box: kinds().layerBox(record.cover) });
    });
    list.filter(function (record) { return !tabs || tabs.hostOf(record.name) === record.name; }).forEach(function (record) {
      var place = record.kind === "anchored" ? { place: "anchored" }       // a new host keeps the group's painted place
        : tabs && record.groupPlace ? copy(record.groupPlace) : chosen(record.name);
      if (place.place === "dock" && held[place.edge]) { place = copy(FLOAT_DEFAULT); }
      if (place.place === "dock") {
        held[place.edge] = record;
        sizes[place.edge] = dockPx(place.edge, place.size);
      }
      S.painted[record.name] = place;
    });
    if (sizes.left !== null && sizes.right !== null
        && window.innerWidth - sidebarWidth() - sizes.left - sizes.right < DOC_MIN) {
      var last = held.left.seq > held.right.seq ? "left" : "right";
      S.painted[held[last].name] = copy(FLOAT_DEFAULT);
      sizes[last] = null;
    }
    if (tabs) { tabs.paint(S.painted, list); }    // every member at its host's place, after the side rule; the shown roots unhidden
    var sheets = list;
    if (!sheets.some(function (record) { return record.name === S.shown; })) {
      S.shown = sheets.length ? sheets[sheets.length - 1].name : null;
    }
    list.forEach(function (record) {
      var place = S.painted[record.name];
      if (place.place === "dock" && (!tabs || tabs.hostOf(record.name) === record.name)) { record.lastDock = copy(place); }
      paint(record, small ? "sheet" : place.place, sheets);
      if (window.hubFrameTabs) { window.hubFrameTabs.hide(record); }   // on every width
    });
    S.stack = S.stack.filter(function (name) {
      var kind = where(S.records[name]);
      return kind === "float" || kind === "anchored";
    });
    S.raise(null);
    if (small) {
      sizes = { left: null, right: null,
        bottom: sheets.length ? Math.round(window.innerHeight / 2) : null };
    }
    EDGES.forEach(function (edge) { setVar(edge, sizes[edge]); });
  }

  // --- keeping the layout ------------------------------------------------------------------

  // Each window's last dock or float place and the stored anchored places, the open windows
  // first; a dock place on an edge taken before becomes the default float place, so one window
  // per edge is docked; an anchored place of a window not opened with stored: true, a window
  // opened with stored: false, a layer and a never-kept name (NEVER) are left out, before the
  // MAX_PANELS cut, so a place left out never takes the room of a kept one.
  function layout() {
    var open = openRecords().map(function (record) { return record.name; });
    var result = {}, edges = {};
    open.concat(Object.keys(S.places).filter(function (name) { return open.indexOf(name) === -1; }))
      .filter(function (name) {                                  // layout.py's NAME, never a layer
        return STORED.test(name) && !NEVER.test(name) && !isLayer(S.records[name]);
      })
      .filter(function (name) {                                  // the places that are kept at all
        var place = clean(S.places[name], name), record = S.records[name];
        return !!place && !(record && (record.stored === false || (place.place === "anchored" && !record.stored)));
      })
      .slice(0, MAX_PANELS).forEach(function (name) {
        var place = clean(S.places[name], name);
        if (place && place.place === "dock" && edges[place.edge]) { place = copy(FLOAT_DEFAULT); }
        if (place && place.place === "dock") { edges[place.edge] = true; }
        if (place) { result[name] = place; }
      });
    return { v: 1, panels: result };
  }

  // One post in flight; a newer layout waits and replaces one that waits already.
  function send(text) {
    if (posting.busy) { posting.queued = text; return; }
    posting.busy = true;
    Promise.resolve().then(function () {
      return window.pemacsStore.layout.panels.save(text ? JSON.parse(text) : null);
    }).catch(function () {
      if (!posting.told) { posting.told = true; say(NOT_SAVED, "refused"); }
    }).then(function () {
      var next = posting.queued;
      posting.busy = false;
      posting.queued = null;
      if (next !== null) { send(next); }
    });
  }
  // `text()` is posted now, or once the saved layout came and was adopted.
  function post(text) {
    if (hold.ready) { send(text()); } else { hold.owed = text; }
  }
  // A user gesture: `work`, then the places the hub keeps (layout()) are posted.
  function gesture(name, work) {
    S.moved[name] = true;
    work();
    post(function () {
      var kept = layout().panels;
      return Object.keys(kept).length ? JSON.stringify({ v: 1, panels: kept }) : "";
    });
  }

  // "Reset layout": every open window at its default (an anchored one back beside its anchor),
  // `layout=` stored; the saved layout, when it comes later, is not adopted.
  function resetLayout() {
    if (window.hubFrameTabs) { window.hubFrameTabs.dissolve(); }
    hold.reset = true;
    S.places = {};
    S.moved = {};
    Object.keys(S.records).forEach(function (name) {   // a closed window follows again too
      S.records[name].lastDock = null;
      S.records[name].moved = false;
    });
    openRecords().filter(function (record) { return !isLayer(record); }).forEach(function (record) {
      S.places[record.name] = defaultPlace(record.name);
      S.moved[record.name] = true;
    });
    refresh();
    post(function () { return ""; });
  }

  // A layout object: the open windows move, the rest is kept for later opens; one that arrives
  // `late` (the saved layout) leaves alone the windows the user moved in this page meanwhile.
  function adopt(object, late) {
    var given = object && typeof object === "object" ? object.panels : null;
    if (!given || typeof given !== "object") { return; }
    Object.keys(given).forEach(function (name) {
      var place = clean(given[name], name);
      if (NAME.test(name) && place && !(late && S.moved[name])) { S.places[name] = place; }
    });
    if (openRecords().length) { refresh(); }
  }

  window.hubFramePlaces = Object.freeze({
    clean: clean, defaultPlace: defaultPlace, floatDefault: floatDefault,
    apply: apply, refresh: refresh, relayout: relayout, setVar: setVar,
    where: where, shownPlace: shownPlace, openRecords: openRecords,
    layout: layout, adopt: adopt, resetLayout: resetLayout, gesture: gesture,
    anchoredBox: anchoredBox, clearHeads: clearHeads, heads: heads, documentArea: documentArea,
    limits: limits, dockPx: dockPx, barHeight: barHeight, sidebarWidth: sidebarWidth
  });
  S = window.hubFrame.bind(window.hubFramePlaces);

  function arrived(layout) {
    var owed = hold.owed;
    if (layout && !hold.reset) { adopt(layout, true); }
    hold.ready = true;
    hold.owed = null;
    if (owed) { send(owed()); }
  }
  window.pemacsStore.layout.panels.get().then(arrived, function () { arrived(null); });
}());
