// rooms/hub2/www/pemacs/pemacs-paneldrag.js — the parts and the gestures of a viewer window.
// window.hubPanelDrag (frozen): attach(root, hooks) -> {heading, body, head, height, tab, paint(view)}, once per
//   window at its first open (the head through hubFrameKinds.head: title, Place select, height button, close);
//   measure (frozen): clean(place), limits(edge), dockPx(edge, percent), barHeight(), sidebarWidth().
// Gestures: the dock handle (pointer and arrow keys), the head (tear off, move, drop on an edge zone or a join
//   zone from hooks.zones()), the corner of a float (the style sheet's resize). html.hub-panel-dragging during a drag.
// Hooks (pemacs-frame.js): place, limits, setSize, tear, dockTo, done, choose, toggleHeight, show,
//   close, zones. The only caller is pemacs-frame.js. createElement and textContent only; ES2017.

(function () {
  "use strict";

  var MOVE_PX = 8, STEP = 1, BIG_STEP = 5, KEYS_DONE_MS = 600, CORNER_DONE_MS = 800;
  var TEAR_W = 40, TEAR_H = 60, KEEP = 48, SIDE_MIN = 300, BOTTOM_MIN = 160, SHARE = 0.6;
  var GROW = { right: "ArrowLeft", left: "ArrowRight", bottom: "ArrowUp" };
  var SHRINK = { right: "ArrowRight", left: "ArrowLeft", bottom: "ArrowDown" };
  var PLACES = [["right", "Right"], ["left", "Left"], ["bottom", "Bottom"], ["float", "Floating"]];
  var EDGES = ["left", "right", "bottom"];
  var serial = 0;

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes).forEach(function (name) {
      element.setAttribute(name, attributes[name]);
    });
    element.textContent = text || "";
    return element;
  }

  function clamp(value, low, high) { return Math.max(low, Math.min(high, value)); }
  function whole(n) { return typeof n === "number" && isFinite(n) ? Math.round(n) : NaN; }

  // --- the measures of a place (hubPanelDrag.measure; the places script reads them) ----------

  function barHeight() {
    var bar = document.getElementById("toolbarContainer");
    return bar ? bar.offsetHeight : 0;
  }
  // The open views manager's width where it narrows the document (above 840 px).
  function sidebarWidth() {
    var outer = document.getElementById("outerContainer");
    var open = !!outer && outer.classList.contains("viewsManagerOpen") && window.innerWidth > 840;
    var width = open ? parseFloat(window.getComputedStyle(outer).getPropertyValue(
      "--viewsManager-width")) : 0;
    return isFinite(width) ? width : 0;
  }
  // The place app/pemacs/layout.py's check_stored takes, or null for a bad shape.
  function clean(place) {
    if (!place || typeof place !== "object") {
      return null;
    }
    if (place.place === "dock") {
      var size = whole(place.size);
      return EDGES.indexOf(place.edge) === -1 || isNaN(size) ? null
        : { place: "dock", edge: place.edge, size: clamp(size, 10, 60) };
    }
    var w = clamp(whole(place.w), 15, 90), h = clamp(whole(place.h), 15, 90);
    var x = whole(place.x), y = whole(place.y);
    return place.place !== "float" || isNaN(w + h + x + y) ? null
      : { place: "float", x: clamp(x, 0, 100 - w), y: clamp(y, 0, 100 - h), w: w, h: h };
  }
  // base: the px of 100 % (the window's width for a side, the height below the toolbar for the
  // bottom); min and max in whole percent of it.
  function limits(edge) {
    var base = Math.max(1, edge === "bottom" ? window.innerHeight - barHeight()
      : window.innerWidth);
    var low = Math.ceil((edge === "bottom" ? BOTTOM_MIN : SIDE_MIN) * 100 / base);
    return { min: clamp(low, 10, 60), max: 60, base: base };
  }
  // A docked panel's px: sides 300 px, the bottom 160 px, at most 60 % of the base.
  function dockPx(edge, percent) {
    var base = limits(edge).base;
    return Math.round(Math.min(SHARE * base,
      Math.max(edge === "bottom" ? BOTTOM_MIN : SIDE_MIN, percent * base / 100)));
  }

  // --- the parts and the gestures -------------------------------------------------------------

  function mark(element, name, value) {
    if (value === null) {
      element.removeAttribute(name);
    } else {
      element.setAttribute(name, value);
    }
  }

  function dragging(on) { document.documentElement.classList.toggle("hub-panel-dragging", on); }

  function capture(element, id) {
    try {
      element.setPointerCapture(id);
    } catch (ignored) {
      // A pointer that is gone already: its pointerup ends the gesture.
    }
  }

  // The Place select's options, filled once.
  function fillOptions(select) {
    PLACES.concat([["reset", "Reset layout"]]).forEach(function (pair) {
      select.appendChild(make("option", { value: pair[0] }, pair[1]));
    });
    select.value = "right";
  }

  // The handle: a pointer drag or the arrow keys; `live` is the size shown meanwhile.
  function wireHandle(root, handle, hooks) {
    var drag = null, timer = null, live = null;
    function show(percent) {
      var range = hooks.limits();
      live = clamp(percent, range.min, range.max);
      hooks.setSize(live);
      handle.setAttribute("aria-valuenow", String(Math.round(live)));
    }
    function end() {
      var size = live;
      live = null;
      if (size !== null) {
        hooks.done({ size: size });
      }
    }
    handle.addEventListener("pointerdown", function (event) {
      var place = hooks.place();
      if (event.button !== 0 || place.place !== "dock" || drag) {
        return;
      }
      event.preventDefault();
      drag = { id: event.pointerId, edge: place.edge };
      capture(handle, event.pointerId);
      dragging(true);
    });
    handle.addEventListener("pointermove", function (event) {
      if (!drag || event.pointerId !== drag.id) {
        return;
      }
      event.preventDefault();
      var box = root.getBoundingClientRect();
      var distance = drag.edge === "right" ? box.right - event.clientX
        : drag.edge === "left" ? event.clientX - box.left : box.bottom - event.clientY;
      show(distance * 100 / hooks.limits().base);
    });
    // The last size lands while the transition is still off.
    ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (type) {
      handle.addEventListener(type, function (event) {
        if (drag && event.pointerId === drag.id) {
          drag = null;
          end();
          dragging(false);
        }
      });
    });
    handle.addEventListener("keydown", function (event) {
      var place = hooks.place();
      var sign = place.place !== "dock" ? 0 : event.key === GROW[place.edge] ? 1
        : event.key === SHRINK[place.edge] ? -1 : 0;
      if (!sign || event.ctrlKey || event.altKey || event.metaKey || drag) {
        return;
      }
      event.preventDefault();
      show((live !== null ? live : place.size) + sign * (event.shiftKey ? BIG_STEP : STEP));
      window.clearTimeout(timer);
      timer = window.setTimeout(end, KEYS_DONE_MS);
    });
    // The panel closed: a drag or the keys' wait ends without a change.
    return function cancel() {
      window.clearTimeout(timer);
      live = null;
      if (drag) {
        drag = null;
        dragging(false);
      }
    };
  }

  // The zone under the pointer gets is-near; its edge, or null.
  function nearZone(zones, x, y) {
    var edge = null;
    zones.forEach(function (zone) {
      var box = zone.getBoundingClientRect();
      var near = x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
      zone.classList.toggle("is-near", near);
      if (near) {
        edge = zone.getAttribute("data-hub-edge");
      }
    });
    return edge;
  }

  // The header: tear off, move with the pointer, drop on an edge.
  function wireHeader(root, head, hooks) {
    var drag = null;
    function start(event) {
      var host = document.getElementById("mainContainer") || document.body;
      var box = root.getBoundingClientRect(), place = hooks.place();
      drag.moving = true;
      dragging(true);
      // An anchored window never docks: no drop zones for it.
      drag.zones = place.anchored === true ? [] : EDGES.map(function (edge) {
        return host.appendChild(make("div", { "class": "hub-drop", "data-hub-edge": edge }));
      });
      if (hooks.zones && place.anchored !== true) { drag.zones = drag.zones.concat(hooks.zones()); }
      if (place.place === "dock") {
        var width = Math.min(box.width, window.innerWidth * TEAR_W / 100);
        drag.dx = clamp(drag.dx, 16, Math.max(16, width - 16));
        drag.dy = clamp(drag.dy, 8, 36);
        hooks.tear(event.clientX - drag.dx, event.clientY - drag.dy,
          Math.round(width * 100 / window.innerWidth),
          Math.round(Math.min(box.height * 100 / window.innerHeight, TEAR_H)));
      }
    }
    function finish(event, cancelled) {
      var gesture = drag;
      if (!gesture || event.pointerId !== gesture.id) {
        return;
      }
      drag = null;
      if (!gesture.moving) {
        return;
      }
      var edge = cancelled ? null : nearZone(gesture.zones, event.clientX, event.clientY);
      removeZones(gesture);
      if (edge) {
        hooks.dockTo(edge);
      }
      hooks.done(edge ? {} : { left: root.offsetLeft, top: root.offsetTop });
      dragging(false);          // after the last change, which lands with the transition off
    }
    head.addEventListener("pointerdown", function (event) {
      var place = hooks.place().place, box = root.getBoundingClientRect();
      if (event.button !== 0 || drag || event.target.closest("select, button, label")
          || (place !== "dock" && place !== "float")) {
        return;
      }
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY, moving: false,
        zones: [], dx: event.clientX - box.left, dy: event.clientY - box.top };
      capture(head, event.pointerId);
    });
    head.addEventListener("pointermove", function (event) {
      if (!drag || event.pointerId !== drag.id) {
        return;
      }
      if (!drag.moving && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) <= MOVE_PX) {
        return;
      }
      if (!drag.moving) {
        start(event);
      }
      event.preventDefault();
      if (hooks.place().place === "float") {
        root.style.left = Math.round(clamp(event.clientX - drag.dx, KEEP - root.offsetWidth,
          window.innerWidth - KEEP)) + "px";
        root.style.top = Math.round(clamp(event.clientY - drag.dy, barHeight(),
          window.innerHeight - KEEP)) + "px";
      }
      nearZone(drag.zones, event.clientX, event.clientY);
    });
    head.addEventListener("pointerup", function (event) { finish(event, false); });
    ["pointercancel", "lostpointercapture"].forEach(function (type) {
      head.addEventListener(type, function (event) { finish(event, true); });
    });
    // The panel closed mid-drag (Esc, close()): the zones and the dragging class go.
    return function cancel() {
      if (drag) {
        removeZones(drag);
        drag = null;
        dragging(false);
      }
    };
  }

  function removeZones(gesture) {
    gesture.zones.forEach(function (zone) {
      if (zone.parentNode) {
        zone.parentNode.removeChild(zone);
      }
    });
    gesture.zones = [];
  }

  // The corner of a floating panel (the style sheet's resize); a size the frame wrote is no change.
  function wireCorner(root, hooks, written) {
    var timer = null;
    if (typeof window.ResizeObserver !== "function") {
      return;
    }
    new window.ResizeObserver(function () {
      if (root.hidden || hooks.place().place !== "float" || !written.box
          || (Math.abs(root.offsetWidth - written.box.w) < 2
            && Math.abs(root.offsetHeight - written.box.h) < 2)) {
        return;
      }
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        if (!root.hidden) { hooks.done({ width: root.offsetWidth, height: root.offsetHeight }); }
      }, CORNER_DONE_MS);
    }).observe(root);
  }

  // view: {kind ("dock", "float", "anchored" or "sheet"), edge, value (the Place
  // select's), box ({left, top, width, height} px for a float; {left, top, width} for an
  // anchored window), range ({min, max, now}, docked)}; null for a closed window. The sheet's
  // own marks are pemacs-sheet.js's.
  function painter(root, parts, written) {
    return function (view) {
      if (!view) {
        parts.cancels.forEach(function (cancel) { cancel(); });
        return;
      }
      var dock = view.kind === "dock", anchored = view.kind === "anchored";
      var select = parts.select, handle = parts.handle;
      root.setAttribute("data-hub-place", view.kind);
      mark(root, "data-hub-edge", dock ? view.edge : null);
      handle.hidden = !dock;
      select.hidden = parts.label.hidden = view.kind === "sheet" || anchored;
      select.value = view.value;
      ["left", "top", "width", "height"].forEach(function (name) {
        if (view.box && view.box[name] !== undefined) {
          root.style[name] = Math.round(view.box[name]) + "px";
        } else {
          root.style.removeProperty(name);
        }
      });
      if (!view.box) {
        root.style.removeProperty("z-index");
      }
      // The corner's observer compares against a floating box only (an anchored one has none).
      written.box = view.box && !anchored && !root.hidden ? { w: root.offsetWidth, h: root.offsetHeight } : null;
      if (dock) {
        handle.setAttribute("aria-orientation", view.edge === "bottom" ? "horizontal" : "vertical");
        handle.setAttribute("aria-valuemin", String(view.range.min));
        handle.setAttribute("aria-valuemax", String(view.range.max));
        handle.setAttribute("aria-valuenow", String(view.range.now));
      }
    };
  }

  // The head is the page's one (hubFrameKinds.head): the title, the Place label and
  // select, the height button, the close button, which calls hooks.close.
  function attach(root, hooks) {
    var id = "hubPanelPlace" + (serial += 1), written = { box: null };
    var parts = {
      label: make("label", { "class": "sr-only", "for": id }, "Place"),
      select: make("select", { "class": "hub-panel-place", id: id, title: "Place" }),
      height: make("button", { type: "button", "class": "hub-panel-height" }, "Full height"),
      body: make("div", { "class": "hub-panel-body" }),
      handle: make("div", { "class": "hub-panel-handle", role: "separator", tabindex: "0",
        "aria-label": "Resize the panel" }),
      tab: make("button", { type: "button", "class": "hub-panel-tab", role: "tab" })
    };
    var head = window.hubFrameKinds.head({ title: "", tools: [parts.label], place: parts.select,
      height: parts.height, onClose: function () { hooks.close(); } });
    parts.heading = head.querySelector(".hub-panel-title");
    [head, parts.body, parts.handle].forEach(function (part) { root.appendChild(part); });
    fillOptions(parts.select);
    parts.select.addEventListener("change", function () { hooks.choose(parts.select.value); });
    parts.height.addEventListener("click", function () { hooks.toggleHeight(); });
    parts.tab.addEventListener("click", function () { hooks.show(); });
    parts.cancels = [wireHandle(root, parts.handle, hooks), wireHeader(root, head, hooks)];
    wireCorner(root, hooks, written);
    return { heading: parts.heading, body: parts.body, head: head, height: parts.height,
      tab: parts.tab, paint: painter(root, parts, written) };
  }

  window.hubPanelDrag = Object.freeze({ attach: attach, measure: Object.freeze({
    clean: clean, limits: limits, dockPx: dockPx, barHeight: barHeight,
    sidebarWidth: sidebarWidth }) });
}());
