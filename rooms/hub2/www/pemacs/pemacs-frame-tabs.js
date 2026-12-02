// rooms/hub2/www/pemacs/pemacs-frame-tabs.js — the frame's window groups: windows as tabs of one window.
// frame_tabs comes from the shortcuts answer and from the Settings window
//   (pemacsSettings calls apply).
// A fresh hubFrame.open of a window whose KNOWN kinds hold "tab" joins the group of the window selected last
//   while frame_tabs is on; the strip div.hub-panel-tabstrip in the shown member's head; a tab dragged out docks,
//   joins another window or floats. Holds the Esc handler ("panel.close"), the outside press of anchored windows,
//   the window resize and the #viewerContainer scroll and slide listeners.
// window.hubFrameTabs (frozen): route, opened, closed, joins, select, hostOf, paint, hide, dissolve, groups,
//   apply(values), on(). Binds through hubFrame.bindTabs at load. No storage, no fetch; ES2017.

(function () {
  "use strict";

  var MOVE_PX = 8, HEAD = 44, EDGES = ["left", "right", "bottom"];

  var S = null;           // the frame's state (hubFrame.bindTabs, below)
  var groups = [];        // {members, host, selected, recent}; `last`: the names selected last, most recent first
  var last = [], owns = {}, focused = {}, noted = {}, strips = {};   // by name: the own hooks, the element last
  var wanted = null;      // focused inside, the own place a lone head drag noted, the strip's signature;
  var drag = null;        // `wanted`: the member that takes the focus at its next show; `drag`: the tab drag
  var swallow = false, enabled = true;   // the click that follows a handled tab drag; the setting frame_tabs

  function byId(id) { return document.getElementById(id); }
  function host() { return byId("mainContainer") || document.body; }
  function places() { return window.hubFramePlaces; }
  function phone() { return !!window.hubSheet && window.hubSheet.phone(); }
  function refresh() { places().refresh(); }
  function openRecords() { return places().openRecords(); }
  function where(record) { return places().where(record); }
  function copy(value) { return value ? JSON.parse(JSON.stringify(value)) : null; }
  function percent(px, base) { return Math.round(px * 100 / Math.max(1, base)); }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function remove(element) { if (element && element.parentNode) { element.parentNode.removeChild(element); } }
  function dragging(on) { document.documentElement.classList.toggle("hub-panel-dragging", on); }
  function part(record, selector) { return record.parts.head ? record.parts.head.querySelector(selector) : null; }

  // --- the groups -------------------------------------------------------------------------

  // A window joins when its kinds hold "tab" and it is neither a layer nor anchored.
  function tabbed(name) {
    return window.hubFrameKinds.KNOWN.some(function (item) { return item.name === name && item.kinds.indexOf("tab") !== -1; });
  }
  function joinable(record) {
    return !!record && record.kind !== "layer" && record.kind !== "anchored" && tabbed(record.name);
  }
  function groupOf(name) {
    return groups.filter(function (group) { return group.members.indexOf(name) !== -1; })[0] || null;
  }
  // Closed or no longer joinable members leave; a group of one goes.
  function prune() {
    groups = groups.filter(function (group) {
      group.members = group.members.filter(function (name) { return joinable(S.records[name]) && S.records[name].open; });
      group.recent = group.recent.filter(function (name) { return group.members.indexOf(name) !== -1; });
      if (group.members.indexOf(group.host) === -1) { group.host = group.members[0]; }
      if (group.members.indexOf(group.selected) === -1) { group.selected = group.recent[0] || group.members[0]; }
      return group.members.length > 1 || drop(group);
    });
  }
  // A group that ends: its host's page-only painted place goes, its own place counts again.
  function drop(group) { var record = S.records[group.host]; if (record) { record.groupPlace = null; } return false; }
  function hostOf(name) {
    prune();
    var group = groupOf(name);
    return group ? group.host : name;
  }
  function touch(name) {
    if (tabbed(name)) { last = [name].concat(last.filter(function (other) { return other !== name; })); }
  }
  // The window selected last that a fresh open of `name` would join, or null.
  function target(name) {
    return last.filter(function (other) {
      return other !== name && !!S.records[other] && S.records[other].open && joinable(S.records[other]);
    })[0] || null;
  }
  function choose(group, name) {
    group.selected = name;
    group.recent = [name].concat(group.recent.filter(function (other) { return other !== name; }));
    touch(name);
  }
  // `name` joins `other`'s group (a new group of the two when it stood alone), selected.
  function join(name, other) {
    var group = groupOf(other);
    if (!group) { group = { members: [other], host: other, selected: other, recent: [other] }; groups.push(group); }
    if (group.members.indexOf(name) === -1) { group.members.push(name); }
    choose(group, name);
  }
  // `name` leaves its group (the one selected before it is selected; the next member becomes the
  // host of a host that left and keeps the group's painted place; one left dissolves).
  function leave(name) {
    var group = groupOf(name);
    if (!group) { return null; }
    group.members = group.members.filter(function (other) { return other !== name; });
    group.recent = group.recent.filter(function (other) { return other !== name; });
    if (group.host === name) {        // the painted place, for the page only; its own stored place stays
      group.host = group.members[0];
      S.records[group.host].groupPlace = places().clean(S.painted[name], group.host);
      S.records[name].groupPlace = null;
    }
    if (group.selected === name) { group.selected = group.recent[0] || group.members[0]; }
    if (group.members.length < 2) { drop(group); groups.splice(groups.indexOf(group), 1); }
    return group.selected;
  }
  function focusInto(record) {
    var kept = focused[record.name], inside = !!kept && kept.isConnected && record.root.contains(kept);
    (inside ? kept : record.root).focus({ preventScroll: true });
  }
  // The member shown next takes the focus at its next hide() when `from` (the one that hides) holds it.
  function want(from, name) {
    if (!phone() && from && from.root.contains(document.activeElement)) { wanted = name; }
  }

  function opened(record, fresh, alone) {
    if (!joinable(record)) { return; }
    var group = groupOf(record.name), other = fresh ? target(record.name) : null;
    if (fresh && enabled && !alone && other && !phone()) {
      join(record.name, other);
    } else if (!fresh && group && group.selected !== record.name) {
      want(S.records[group.selected], record.name);
      choose(group, record.name);
    }
    touch(record.name);
  }
  // finish() removed the root before this: a focus it held is on the body, so the next member takes it.
  function closed(record) {
    var next = leave(record.name), active = document.activeElement;
    last = last.filter(function (other) { return other !== record.name; });
    delete focused[record.name];
    delete noted[record.name];
    if (next && !phone() && (!active || active === document.body)) { wanted = next; }
  }
  function joins(name) {
    var record = S.records[name];
    return enabled && !phone() && tabbed(name) && (!record || joinable(record)) && !!target(name);
  }
  function select(name) {
    var record = S.records[name];
    if (!record || !record.open) { return false; }
    var group = phone() ? null : groupOf(name);
    if (phone()) {
      S.shown = name; touch(name); refresh();
    } else if (group && group.selected !== name) {
      want(S.records[group.selected], name);
      choose(group, name);
      refresh();
      wanted = null;
    } else {
      touch(name);
      if (/^(float|anchored)$/.test(where(record))) { S.raise(name); }
    }
    return true;
  }
  // Places' apply, after the side rule: every non-host member is painted at its host's place.
  function paint(painted, list) {
    prune();
    (list || []).forEach(function (record) {      // the roots that show are shown when the painter measures
      if (!groupOf(record.name) || groupOf(record.name).selected === record.name) { record.root.hidden = false; }
    });
    groups.forEach(function (group) {
      group.members.forEach(function (name) {
        if (name !== group.host && painted[group.host]) { painted[name] = copy(painted[group.host]); }
      });
    });
  }
  function dissolve() { groups.forEach(drop); groups = []; }
  function groupsCopy() { return groups.map(function (g) { return { host: g.host, members: g.members.slice(), selected: g.selected }; }); }

  // --- the strip and the hidden roots --------------------------------------------------------

  function removeStrip(record) {
    var strip = part(record, ":scope > div.hub-panel-tabstrip"), title = part(record, ":scope > span.hub-panel-title");
    if (strip && drag) { return; }                 // untouched while a tab drag is under way
    remove(strip);
    if (title) { title.hidden = false; }
    delete strips[record.name];
  }
  function buildStrip(record, group) {
    var head = record.parts.head, title = part(record, ":scope > span.hub-panel-title");
    var strip = part(record, ":scope > div.hub-panel-tabstrip");
    var signature = group.members.map(function (name) {
      return name + "\u0001" + S.records[name].title + "\u0001" + (name === group.selected);
    }).join("\u0002");
    if (!head || drag || (strip && strips[record.name] === signature)) { return; }
    strip = strip || make("div", { "class": "hub-panel-tabstrip", role: "tablist", "aria-label": "Windows" });
    while (strip.firstChild) { strip.removeChild(strip.firstChild); }
    group.members.forEach(function (name) {
      var tab = make("button", { type: "button", "class": "hub-panel-tab", role: "tab", "data-hub-tab": name,
        "aria-selected": String(name === group.selected) }, S.records[name].title);
      tab.addEventListener("click", function (event) {   // Enter or Space (detail 0) always selects
        if (swallow && event.detail !== 0) { swallow = false; return; }
        swallow = false; select(name);
      });
      [["pointerdown", tabDown], ["pointermove", tabMove], ["pointerup", tabUp], ["pointercancel", tabCancel],
        ["lostpointercapture", tabCancel]].forEach(function (pair) { tab.addEventListener(pair[0], pair[1]); });
      strip.appendChild(tab);
    });
    if (title) { title.hidden = true; head.insertBefore(strip, title.nextSibling); } else { head.appendChild(strip); }
    strips[record.name] = signature;
  }
  // Places' apply, after each paint, on every width: a member not selected is hidden, the selected
  // one carries the strip; on the phone only a strip the root still holds goes (the sheet's hidden stays).
  function hide(record) {
    var group = phone() ? null : groupOf(record.name);
    if (!group) {
      removeStrip(record);
      if (!phone()) { record.root.hidden = false; }
    } else if (group.selected !== record.name) {
      record.root.hidden = true;
      removeStrip(record);
    } else {
      record.root.hidden = false;
      buildStrip(record, group);
    }
    if (wanted === record.name && !phone() && !record.root.hidden) { wanted = null; focusInto(record); }
  }

  // --- the tab drag and the join zones ------------------------------------------------------

  // The zone under the pointer gets is-near; its data-hub-edge, or null.
  function near(zones, x, y) {
    var edge = null;
    zones.forEach(function (zone) {
      var box = zone.getBoundingClientRect(), inside = x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
      zone.classList.toggle("is-near", inside);
      if (inside) { edge = zone.getAttribute("data-hub-edge"); }
    });
    return edge;
  }
  // A join zone over the head of every other shown joinable window outside `name`'s group.
  function joinZones(name) {
    var mine = groupOf(name), out = [];
    if (phone()) { return out; }
    openRecords().forEach(function (other) {
      if (other.name === name || !joinable(other) || other.root.hidden || !other.parts.head) { return; }
      if (mine && mine.members.indexOf(other.name) !== -1) { return; }
      var box = other.parts.head.getBoundingClientRect(), high = Math.max(box.height, HEAD);
      var zone = make("div", { "class": "hub-drop hub-drop-join", "data-hub-edge": "join:" + other.name, "aria-hidden": "true" });
      [["left", box.left], ["top", box.top], ["width", box.width], ["height", high]].forEach(function (pair) {
        zone.style[pair[0]] = Math.round(pair[1]) + "px";
      });
      out.push(host().appendChild(zone));
    });
    return out;
  }
  // `name` joins `other` as the selected member with `place`, its own place from before the drag.
  function joinTo(name, other, place) {
    var record = S.records[name], target = S.records[other];
    if (!record || !record.open || !joinable(record) || !target || !target.open || !joinable(target)) { return false; }
    leave(name);
    var own = places().clean(place, name);
    if (own) { S.places[name] = own; }
    record.tornFrom = null;
    join(name, other);
    refresh();
    return true;
  }
  function tabDown(event) {
    var name = event.currentTarget.getAttribute("data-hub-tab"), record = S.records[name];
    swallow = false;
    if (event.button !== 0 || phone() || drag || !record || !record.open) { return; }
    drag = { id: event.pointerId, name: name, tab: event.currentTarget, x: event.clientX, y: event.clientY,
      moving: false, ghost: null, zones: [], own: copy(S.places[name]) };
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch (ignored) { /* a pointer gone already */ }
  }
  function tabMove(event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    if (!drag.moving) {
      if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) <= MOVE_PX) { return; }
      drag.moving = true;
      dragging(true);
      drag.ghost = host().appendChild(make("div", { "class": "hub-panel-ghost", "aria-hidden": "true" }, drag.tab.textContent));
      drag.zones = EDGES.map(function (edge) {
        return host().appendChild(make("div", { "class": "hub-drop", "data-hub-edge": edge }));
      }).concat(joinZones(drag.name));
    }
    event.preventDefault();
    drag.ghost.style.left = Math.round(event.clientX + 8) + "px";
    drag.ghost.style.top = Math.round(event.clientY + 8) + "px";
    near(drag.zones, event.clientX, event.clientY);
  }
  function endDrag(gesture) { gesture.zones.concat([gesture.ghost]).forEach(remove); dragging(false); }
  // The release: out onto an edge, into another window's group or as a float at the drop point.
  function tabUp(event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    var gesture = drag, name = gesture.name, record = S.records[name], group = groupOf(name);
    drag = null;
    if (!gesture.moving) { refresh(); return; }      // the strip left alone during the press is drawn again
    swallow = true;
    var edge = near(gesture.zones, event.clientX, event.clientY), x = event.clientX, y = event.clientY;
    var box = gesture.tab.parentNode ? gesture.tab.parentNode.getBoundingClientRect() : null;
    endDrag(gesture);
    if (!record.open || !group) { refresh(); return; }
    if (edge && edge.indexOf("join:") === 0) {
      joinTo(name, edge.slice(5), gesture.own);
    } else if (edge) {
      leave(name);
      record.tornFrom = places().clean(gesture.own, name);
      places().gesture(name, function () { window.hubFrame.dock(name, edge); });
    } else if (box && x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) {
      refresh(); return;
    } else {
      floatAt(name, group, x, y);
    }
    touch(name);
  }
  // A float whose top-left is the drop point, at the size the group had (the shown root's).
  function floatAt(name, group, left, top) {
    var root = (S.records[group.selected] || S.records[name]).root, width = root.offsetWidth, height = root.offsetHeight;
    leave(name);
    var spot = places().clearHeads({ left: left, top: top, width: width, height: height }, places().heads(name));
    S.places[name] = places().clean({ place: "float", x: percent(spot.left, window.innerWidth),
      y: percent(spot.top, window.innerHeight), w: percent(width, window.innerWidth),
      h: percent(height, window.innerHeight) }, name) || places().floatDefault();
    S.records[name].tornFrom = null;
    places().gesture(name, refresh);
    S.raise(name);
  }
  // A cancel only before a handled release: the ghost and the zones go, nothing changes.
  function tabCancel(event) {
    if (!drag || event.pointerId !== drag.id) { return; }
    var gesture = drag; drag = null;
    if (gesture.moving) { endDrag(gesture); }
    refresh();
  }

  // --- the routed hooks ---------------------------------------------------------------------

  // The hooks pemacs-paneldrag.js gets: a non-host member of a group (wide screens only) acts through its host's
  // own hooks, so a gesture on the group's head, handle, corner or Place select moves the host.
  function route(record, own) {
    var name = record.name, joined = false;        // `joined`: the done after a join posts nothing new
    owns[name] = own;
    function hostHooks(moves) {       // `moves`: a gesture on the group posts the host's page-only place
      var lead = S.records[hostOf(name)], group = phone() ? null : groupOf(name);
      if (moves && lead && lead.groupPlace) { S.places[lead.name] = lead.groupPlace; lead.groupPlace = null; }
      return group && group.host !== name ? owns[group.host] : own;
    }
    function via(key, moves) {
      return function () { var hooks = hostHooks(moves); return hooks[key].apply(null, arguments); };
    }
    // The host's own done would measure its hidden root: the shown root's box goes into its float place.
    function done(change) {
      if (joined) { joined = false; return; }
      var hooks = hostHooks(true), target = phone() ? name : hostOf(name), hostRecord = S.records[target];
      var place = hooks === own || change.left === undefined ? null : copy(places().shownPlace(target));
      if (!place || place.place !== "float") { hooks.done(change); return; }
      var spot = places().clearHeads({ left: change.left, top: change.top, width: record.root.offsetWidth,
        height: record.root.offsetHeight }, places().heads(target));
      place.x = percent(spot.left, window.innerWidth);
      place.y = percent(spot.top, window.innerHeight);
      S.places[target] = places().clean(place, target) || place;
      hostRecord.tornFrom = null;
      if (hostRecord.stored === false) { S.moved[target] = true; refresh(); } else { places().gesture(target, refresh); }
    }
    // "join:<name>": a lone head dropped on a join zone joins with its place from before the drag.
    function dockTo(edge) {
      if (typeof edge === "string" && edge.indexOf("join:") === 0) {
        var place = record.tornFrom ? copy(record.tornFrom) : noted[name];
        delete noted[name];
        joined = joinTo(name, edge.slice(5), place);
        return;
      }
      hostHooks(true).dockTo(edge);
    }
    function tear(left, top, w, h) {
      var hooks = hostHooks(true);
      hooks.tear(left, top, w, h);
      if (hooks !== own) { S.raise(name); }      // tear raised the host's hidden root
    }
    // A lone window's head drag gets the join zones; a group's head drag moves the group, offers none.
    function zones() {
      if (!joinable(record) || (!phone() && groupOf(name))) { return []; }   // never for a window that never joins
      noted[name] = copy(S.places[name]);
      return joinZones(name);
    }
    record.root.addEventListener("pointerdown", function () { if (record.open && joinable(record)) { touch(name); } }, true);
    record.root.addEventListener("focusin", function (event) { focused[name] = event.target; });
    return { place: via("place"), limits: via("limits"), setSize: via("setSize"), choose: via("choose", true),
      toggleHeight: via("toggleHeight"), done: done, tear: tear,
      dockTo: dockTo, zones: zones,
      show: function () { if (phone()) { own.show(); } else { select(name); } },
      close: function () { own.close(); } };
  }

  // The setting: true or "on" turns the joining on, false or "off" off, anything else is no change.
  function apply(values) {
    var value = values && typeof values === "object" ? values.frame_tabs : undefined;
    if (value === true || value === "on" || value === false || value === "off") { enabled = value === true || value === "on"; }
  }
  function on() { return enabled; }

  var module = Object.freeze({
    route: route, opened: opened, closed: closed, joins: joins, select: select, hostOf: hostOf,
    paint: paint, hide: hide, dissolve: dissolve, groups: groupsCopy, apply: apply, on: on
  });
  window.hubFrameTabs = module;
  S = window.hubFrame.bindTabs(module);
  if (window.hubKeys) { window.hubKeys.ready(apply); }

  // --- Esc, the outside press, the window, the sidebar ------------

  if (window.hubKeys) {
    window.hubKeys.on("panel.close", function () {
      var active = document.activeElement;
      var root = active && active.closest ? active.closest(".hub-panel") : null;
      var name = root ? root.getAttribute("data-hub-panel") : null;
      var record = name ? S.records[name] : null;
      if (!record || !record.open || record.closing || record.esc === false) { return false; }
      S.close(name);                  // while the close question asks, its own Esc answers it
      return true;
    });
  }

  // A press outside an anchored window (and outside its anchor element) closes it, unless its
  // opener said closeOutside: false (the box's window: the boxes' own rule closes it).
  document.addEventListener("pointerdown", function (event) {
    var target = event.target;
    openRecords().forEach(function (record) {
      if (record.kind !== "anchored" || record.closeOutside === false) { return; }
      if (record.root.contains(target)) { return; }
      if (record.anchor instanceof window.Element && record.anchor.contains(target)) { return; }
      S.close(record.name);
    });
  }, true);

  function resized() { if (openRecords().length) { refresh(); } }
  window.addEventListener("resize", resized);

  // The vendored rule slides #viewerContainer in 200 ms; when a slide ends after a dock change
  // or with a docked window, the windows and the page lay out again.
  document.addEventListener("DOMContentLoaded", function () {
    var container = byId("viewerContainer");
    if (window.hubSheet) { window.hubSheet.onChange(resized); }
    if (!container) { return; }
    container.addEventListener("scroll", S.follow, { passive: true });
    container.addEventListener("transitionend", function (event) {
      if (event.target === container && (S.slid
          || openRecords().some(function (record) { return where(record) === "dock"; }))) {
        S.slid = false;
        if (openRecords().length) { places().apply(); }     // a change here slides once more
        places().relayout();
      }
    });
  });
}());
