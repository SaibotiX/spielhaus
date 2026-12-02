// rooms/hub2/www/pemacs/pemacs-frame-kinds.js — the frame's known windows, its one head, its status line, the layer.
// KNOWN holds the bundle's windows only.
// window.hubFrameKinds (frozen):
//   KNOWN: [{name, kinds}]: pages, gear, barmore, popover (anchored, sheet); boxes, ai (the AI terminal: dock, float,
//     sheet, tab); chart, sketch, settings (float, sheet, tab). hubFrame.open of another name says and throws.
//   known(name), refuse(name), check(name), stopKeys(element) (keys and pastes stop in the bubble phase),
//   head(options) -> div.hub-panel-head (title, tools, place, height, the close button), line(root, text, refused)
//   -> the window's p.hub-line, layerBox(cover), isLayer(record), openLayer(record, given, frame),
//   bindLayer(record, given, host).
// Loaded last; pemacs-frame.js and pemacs-frame-places.js read it at call time. No storage; createElement,
//   textContent, style properties; ES2017.

(function () {
  "use strict";

  var REFUSED = "This window is not known to the page.";
  var NAME = /^[a-z][a-z0-9-]{0,19}$/;         // a window's name in the page ("settings")
  var busWatched = false;                       // the viewer's "resize" re-covers a layer, once hooked
  var STOPPED = ["keydown", "keyup", "copy", "cut", "paste"];
  var BOX = ["left", "top", "width", "height"];

  function entry(name, kinds) {
    return Object.freeze({ name: name, kinds: Object.freeze(kinds) });
  }

  // Every window name of the page with the kinds its calls pass (and the sheet of the phone
  // for every kind but a layer).
  var KNOWN = Object.freeze([
    entry("pages", ["anchored", "sheet"]),
    entry("gear", ["anchored", "sheet"]),
    entry("barmore", ["anchored", "sheet"]),
    entry("popover", ["anchored", "sheet"]),
    entry("boxes", ["dock", "float", "sheet", "tab"]),
    entry("ai", ["dock", "float", "sheet", "tab"]),
    entry("chart", ["float", "sheet", "tab"]),
    entry("sketch", ["float", "sheet", "tab"]),
    entry("settings", ["float", "sheet", "tab"])
  ]);

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes).forEach(function (name) {
      element.setAttribute(name, attributes[name]);
    });
    element.textContent = text || "";
    return element;
  }
  function isElement(value) { return !!value && value.nodeType === 1; }
  // Keys and pastes meant for a window never reach the viewer: a root's and a layer's.
  function stopKeys(element) {
    STOPPED.forEach(function (type) {
      element.addEventListener(type, function (event) { event.stopPropagation(); });
    });
  }

  // --- the known names -------------------------------------------------------------------

  function known(name) {
    return KNOWN.some(function (item) { return item.name === name; });
  }
  // The refusal: said on the page's status line first (when the bridge is there), then thrown.
  function refuse(name) {
    if (window.hubViewer && typeof window.hubViewer.say === "function") {
      window.hubViewer.say(REFUSED, "refused");
    }
    throw new Error("hubFrame: unknown window " + name + "; add it to KNOWN");
  }
  // hubFrame.open: the name's letters first, then KNOWN.
  function check(name) {
    if (typeof name !== "string" || !NAME.test(name)) {
      throw new TypeError("hubFrame.open: a name of the letters a to z, digits and dashes");
    }
    if (!known(name)) { refuse(name); }
  }

  // --- the one head -----------------------------------------------------------------------

  function head(options) {
    var given = options || {};
    var root = make("div", { "class": "hub-panel-head" });
    root.appendChild(make("span", { "class": "hub-panel-title" },
      typeof given.title === "string" ? given.title : ""));
    (Array.isArray(given.tools) ? given.tools : []).forEach(function (tool) {
      if (isElement(tool)) { root.appendChild(tool); }
    });
    [given.place, given.height].forEach(function (part) {
      if (isElement(part)) { root.appendChild(part); }
    });
    var label = typeof given.closeLabel === "string" && given.closeLabel ? given.closeLabel : "Close";
    var shut = make("button", { type: "button", "class": "hub-panel-close", "aria-label": label }, "×");
    shut.addEventListener("click", function () {
      if (typeof given.onClose === "function") { given.onClose(); return; }
      var panel = shut.closest("[data-hub-panel]");
      if (panel && window.hubFrame) { window.hubFrame.close(panel.getAttribute("data-hub-panel")); }
    });
    root.appendChild(shut);
    return root;
  }

  // --- the one status line of a window ---------------------------------------------------

  function line(root, text, refused) {
    if (!isElement(root)) { return null; }
    var found = root.querySelector(":scope > p.hub-line");
    if (!found) {
      found = make("p", { "class": "hub-line", "aria-live": "polite" });
      root.appendChild(found);
    }
    var words = typeof text === "string" ? text : "";
    found.textContent = words;
    found.classList.toggle("hub-line-refused", refused === true);
    found.hidden = words === "";
    return found;
  }

  // --- the kind layer ----------------------------------------------------------------------

  function layerBox(cover) {
    var box = isElement(cover) ? cover.getBoundingClientRect() : null;
    var out = {};
    BOX.forEach(function (name) { out[name] = box ? Math.round(box[name]) : 0; });
    return out;
  }
  function isLayer(record) { return !!record && record.kind === "layer"; }

  // The layer's painter: the box in px over its cover; null (closed) clears it.
  function layerPainter(record) {
    return function (view) {
      var style = record.root.style;
      BOX.forEach(function (name) {
        if (view && view.box) {
          style[name] = Math.round(view.box[name]) + "px";
        } else {
          style.removeProperty(name);
        }
      });
    };
  }

  // The layer's open (pemacs-frame.js's openLayer): the record bound to its mount, counted among
  // the open windows, the viewer's "resize" hooked once a bus exists, painted, focused when fresh.
  // frame: {host, state (the frame's S), refresh, follow}.
  function openLayer(record, given, frame) {
    var fresh = !record.open, bus;
    record.kind = "layer";
    if (typeof given.onClose === "function") { record.onClose = given.onClose; }
    if (typeof given.esc === "boolean") { record.esc = given.esc; }
    bindLayer(record, given, frame.host);
    if (fresh) { record.open = true; record.seq = frame.state.order += 1; }
    bus = busWatched || !window.hubViewer ? null : window.hubViewer.bus();
    if (bus) { busWatched = true; bus.on("resize", frame.follow); }
    frame.refresh();
    if (fresh) { record.root.focus({ preventScroll: true }); }
    return record.root;
  }

  function bindLayer(record, given, host) {
    var mount = isElement(given.mount) ? given.mount : record.root;
    if (!isElement(mount)) {
      throw new TypeError("hubFrame.open: a layer needs a mount element");
    }
    if (mount !== record.root) {
      if (record.root && record.root.parentNode) { record.root.parentNode.removeChild(record.root); }
      record.root = record.mount = mount;
      record.parts = { heading: null, body: null, head: null, height: null, tab: null,
        paint: layerPainter(record) };
      stopKeys(mount);
      mount.classList.add("hub-panel");
      mount.setAttribute("data-hub-panel", record.name);
      mount.setAttribute("data-hub-place", "layer");
      if (!mount.hasAttribute("tabindex")) { mount.setAttribute("tabindex", "-1"); }
    }
    if (isElement(given.cover)) { record.cover = given.cover; }
    if (mount.parentNode !== host) { host.appendChild(mount); }
    return mount;
  }

  window.hubFrameKinds = Object.freeze({
    KNOWN: KNOWN,
    known: known,
    refuse: refuse,
    check: check,
    head: head,
    line: line,
    layerBox: layerBox,
    isLayer: isLayer,
    bindLayer: bindLayer,
    openLayer: openLayer,
    stopKeys: stopKeys
  });
}());
