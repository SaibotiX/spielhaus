// rooms/hub2/www/pemacs/pemacs-sketch.js — the one drawing component: a floating window with a pad, pen and eraser.
// A background is an image, a canvas, a blob: address or a same-origin path.
// API: window.hubSketch (frozen)
//   open({title, strokes, ratio, background, onDone(canvas, strokes, size), onCancel()}) -> {close(), strokes()}: the frame's
//     float window "sketch" (Colour, Width, Eraser, Clear; Done, Cancel); a second open ends the first as a Cancel
//   render(strokes, width, height, crop, scale) -> canvas; toUrl(...) -> Promise<blob: address> (the caller revokes it)
//   COLOURS, WIDTHS: the pen's [name, value] pairs
// A stroke is {points: [[x, y] fractions], colour, width, eraser}. Reads window.hubFrame. Posts nothing, stores nothing.
// createElement and textContent only, style-property writes only, no key listener. ES2017.

(function () {
  "use strict";

  var COLOURS = [["Black", "#000000"], ["Blue", "#1f4fd1"], ["Red", "#c8102e"]];
  var WIDTHS = [["Thin", 2], ["Medium", 4], ["Thick", 8]];
  var ERASER = 16, MAX_RATIO = 2, MAX_SIDE = 2000, CANVAS_LIMIT = 4095, REFERENCE = 400;
  var DEFAULT_RATIO = 3 / 2, MIN_HEIGHT = 48, SLACK = 4, BORDER = 2;
  var NAME = "sketch", TITLE = "Draw", COLOUR_WORD = "Colour", WIDTH_WORD = "Width";
  var NOT_READY = "The drawing area could not be measured; reload the page.";
  var HEXES = COLOURS.map(function (pair) { return pair[1]; });
  [COLOURS, WIDTHS].forEach(function (list) { list.forEach(Object.freeze); Object.freeze(list); });
  var current = null;          // the open drawing: {end(cancel)}

  function make(tag, className, text, parent) {
    var element = document.createElement(tag);
    if (className) { element.className = className; }
    if (text) { element.textContent = text; }
    if (parent) { parent.appendChild(element); }
    return element;
  }
  function button(text, parent, onClick) {
    var made = make("button", "hub-action", text, parent);
    made.type = "button";
    made.addEventListener("click", onClick);
    return made;
  }
  function positive(value, fallback) {
    var n = Number(value);
    return isFinite(n) && n > 0 ? n : fallback;
  }
  function finite(value, fallback) {
    var n = Number(value);
    return isFinite(n) ? n : fallback;
  }
  function unit(value) { return Math.min(1, Math.max(0, value)); }
  function round4(value) { return Math.round(value * 10000) / 10000; }
  function clampRatio(value) { return Math.min(MAX_RATIO, Math.max(1 / MAX_RATIO, positive(value, DEFAULT_RATIO))); }
  function px(text) { var n = parseFloat(text); return isFinite(n) ? n : 0; }
  // A live selection of the document goes: a stray selection must never keep the pen from drawing.
  function collapse() {
    try {
      var s = document.getSelection ? document.getSelection() : null;
      if (s && !s.isCollapsed) { s.removeAllRanges(); }
    } catch (error) {
      return;                                            // nothing to collapse
    }
  }

  // --- the strokes ------------------------------------------------------------------------------------------
  // One stroke as this script draws it: a known colour, a sane width, points inside the area.
  function clean(stroke) {
    var given = stroke || {}, points = Array.isArray(given.points) ? given.points : [];
    return {
      points: points.filter(function (p) {
        return Array.isArray(p) && isFinite(Number(p[0])) && isFinite(Number(p[1]));
      }).map(function (p) { return [unit(Number(p[0])), unit(Number(p[1]))]; }),
      colour: HEXES.indexOf(given.colour) !== -1 ? given.colour : HEXES[0],
      width: Math.min(ERASER * 2, positive(given.width, WIDTHS[0][1])),
      eraser: given.eraser === true
    };
  }
  function cleanAll(list) {
    return (Array.isArray(list) ? list : []).map(clean).filter(function (s) { return s.points.length > 0; });
  }
  function copyAll(list) {
    return list.map(function (s) {
      return { points: s.points.map(function (p) { return [p[0], p[1]]; }), colour: s.colour, width: s.width,
        eraser: s.eraser };
    });
  }

  // The points of one stroke into a context: x of the area w × h px, less the crop's corner, times scale.
  // erase "out" takes away what lies under an eraser (the pad's layer over a picture); else an eraser paints white.
  function trace(context, stroke, points, w, h, x0, y0, scale, erase) {
    if (!points.length) { return; }
    context.globalCompositeOperation = stroke.eraser && erase === "out" ? "destination-out" : "source-over";
    context.strokeStyle = stroke.eraser ? "#ffffff" : stroke.colour;
    context.lineWidth = Math.max(0.5, stroke.width * w / REFERENCE * scale);
    context.lineCap = "round";
    context.lineJoin = "round";
    context.beginPath();
    points.forEach(function (p, i) {
      var x = (p[0] * w - x0) * scale, y = (p[1] * h - y0) * scale;
      if (i === 0) {
        context.moveTo(x, y);
        context.lineTo(x + 0.01, y);         // a tap leaves a dot
      } else {
        context.lineTo(x, y);
      }
    });
    context.stroke();
    context.globalCompositeOperation = "source-over";
  }
  function paint(context, strokes, w, h, x0, y0, scale, erase) {
    strokes.forEach(function (stroke) { trace(context, stroke, stroke.points, w, h, x0, y0, scale, erase); });
  }
  function white(context, canvas) {
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
  }

  // The strokes on white, cropped and scaled (pure: a new canvas, nothing else touched).
  function render(strokes, width, height, crop, scale) {
    var w = positive(width, 1), h = positive(height, 1), c = crop || {};
    var box = { x: finite(c.x, 0), y: finite(c.y, 0), w: positive(c.w, w), h: positive(c.h, h) };
    var s = Math.min(positive(scale, 1), CANVAS_LIMIT / Math.max(box.w, box.h));
    var canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(box.w * s));
    canvas.height = Math.max(1, Math.round(box.h * s));
    var context = canvas.getContext("2d");
    white(context, canvas);
    paint(context, cleanAll(strokes), w, h, box.x, box.y, s, "white");
    return canvas;
  }
  function toUrl(strokes, width, height, crop, scale) {
    var canvas = render(strokes, width, height, crop, scale);
    return new Promise(function (resolve, reject) {
      canvas.toBlob(function (blob) {
        if (blob) { resolve(URL.createObjectURL(blob)); } else { reject(new Error("hubSketch: no picture")); }
      }, "image/png");
    });
  }

  // --- the background -------------------------------------------------------------------------------------
  function addressOf(background) {
    var text = String(background);
    if (text.indexOf("blob:") === 0) { return text; }
    // A path of the hub's own origin only: never another site's address.
    if (text.charAt(0) === "/" && text.charAt(1) !== "/" && text.charAt(1) !== "\\") { return text; }
    return null;
  }
  // A Promise of something drawImage takes, or of null without one or when it does not load.
  function pictureOf(background) {
    if (!background) { return Promise.resolve(null); }
    if (background instanceof HTMLCanvasElement) {
      return Promise.resolve(background.width && background.height ? background : null);
    }
    var image = background instanceof HTMLImageElement ? background : null;
    if (!image) {
      var address = addressOf(background);
      if (!address) { return Promise.resolve(null); }
      image = new Image();
      image.src = address;
    }
    if (image.complete) { return Promise.resolve(image.naturalWidth ? image : null); }
    return new Promise(function (resolve) {
      image.addEventListener("load", function () { resolve(image.naturalWidth ? image : null); }, { once: true });
      image.addEventListener("error", function () { resolve(null); }, { once: true });
    });
  }
  function sizeOf(picture) {
    return { w: picture.naturalWidth || picture.width || 1, h: picture.naturalHeight || picture.height || 1 };
  }
  function drawPicture(context, picture, w, h) {
    var size = sizeOf(picture), s = Math.min(w / size.w, h / size.h);
    context.drawImage(picture, (w - size.w * s) / 2, (h - size.h * s) / 2, size.w * s, size.h * s);
  }

  // --- one drawing in the window ----------------------------------------------------------------------------
  function session(o) {
    var strokes = cleanAll(o.strokes), pen = { colour: 0, width: 0, eraser: false };
    var ratio = clampRatio(o.ratio), picture = null, ready = !o.background, ended = false;
    var area = { w: 0, h: 0, scale: 1, dpr: 1 }, active = null, body = null, observer = null, refused = false;
    var win = make("div", "hub-sketch-window");
    var tools = make("div", "hub-sketch-tools", "", win);
    var pad = make("canvas", "hub-sketch-pad", "", win);
    var actions = make("div", "hub-sketch-actions", "", win);
    var layer = document.createElement("canvas");      // the strokes alone, laid over the picture
    actions.setAttribute("data-hub-sheet-actions", "");
    pad.setAttribute("aria-label", "Drawing area");
    pad.style.touchAction = "none";                     // a style-property write, never a style attribute
    pad.style.flex = "0 0 auto";                        // the script keeps the ratio, not the flex box
    pad.style.alignSelf = "center";

    var colour = button("", tools, function () {
      pen.colour = (pen.colour + 1) % COLOURS.length;
      pen.eraser = false;
      label();
    });
    var thickness = button("", tools, function () {
      pen.width = (pen.width + 1) % WIDTHS.length;
      label();
    });
    var eraser = button("Eraser", tools, function () {
      pen.eraser = !pen.eraser;
      label();
    });
    button("Clear", tools, function () {
      strokes.length = 0;
      active = null;
      drawLayer();
      show();
    });
    button("Done", actions, done);
    button("Cancel", actions, function () { end(true); });
    function label() {
      var c = COLOURS[pen.colour], t = WIDTHS[pen.width];
      colour.textContent = c[0];
      colour.setAttribute("aria-label", COLOUR_WORD + ": " + c[0]);
      colour.title = COLOUR_WORD + ": " + c[0];
      colour.style.color = c[1];
      thickness.textContent = t[0];
      thickness.setAttribute("aria-label", WIDTH_WORD + ": " + t[0]);
      thickness.title = WIDTH_WORD + ": " + t[0];
      eraser.setAttribute("aria-pressed", String(pen.eraser));
    }
    label();

    // The largest area of the ratio between the strip and the row; the body scrolls when there is no height.
    function fit() {
      if (ended) { return; }
      var host = body || win, style = window.getComputedStyle(host), gap = px(window.getComputedStyle(win).rowGap);
      var roomW = host.clientWidth - px(style.paddingLeft) - px(style.paddingRight) - BORDER - SLACK;
      var roomH = host.clientHeight - px(style.paddingTop) - px(style.paddingBottom) - BORDER - SLACK
        - tools.offsetHeight - actions.offsetHeight - 2 * gap;
      if (roomW <= 0) { return; }                        // not painted yet: the observer calls again
      var w = roomW, h = w / ratio;
      if (roomH >= MIN_HEIGHT && h > roomH) { h = roomH; w = h * ratio; }
      w = Math.max(1, Math.floor(w));
      h = Math.max(1, Math.floor(h));
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (w === area.w && h === area.h && dpr === area.dpr) { return; }
      var scale = Math.min(dpr, CANVAS_LIMIT / Math.max(w, h));
      area = { w: w, h: h, scale: scale, dpr: dpr };
      pad.style.width = w + "px";
      pad.style.height = h + "px";
      pad.width = layer.width = Math.max(1, Math.round(w * scale));
      pad.height = layer.height = Math.max(1, Math.round(h * scale));
      drawLayer();
      show();
    }
    function drawLayer() {
      var context = layer.getContext("2d");
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.clearRect(0, 0, layer.width, layer.height);
      paint(context, strokes, area.w, area.h, 0, 0, area.scale, "out");
    }
    function show() {
      var context = pad.getContext("2d");
      white(context, pad);
      if (picture) { drawPicture(context, picture, pad.width, pad.height); }
      context.drawImage(layer, 0, 0);
    }

    // --- the pen: mouse, pen or finger --------------------------------------------------------------------
    function point(event) {
      var r = pad.getBoundingClientRect();
      var w = pad.clientWidth || r.width || 1, h = pad.clientHeight || r.height || 1;
      return [round4(unit((event.clientX - r.left - pad.clientLeft) / w)),
        round4(unit((event.clientY - r.top - pad.clientTop) / h))];
    }
    function segment(stroke, points) {
      trace(layer.getContext("2d"), stroke, points, area.w, area.h, 0, 0, area.scale, "out");
      show();
    }
    function lines() { return window.hubFrame && typeof window.hubFrame.line === "function"; }
    pad.addEventListener("pointerdown", function (event) {
      collapse();                                        // before every other step
      if (!ended && !area.w) {
        fit();                                           // once: the observer may not have called yet
        if (!area.w) {
          if (lines()) { window.hubFrame.line(win, NOT_READY, true); refused = true; }
          return;
        }
      }
      if (refused && lines()) { window.hubFrame.line(win, "", false); refused = false; }   // measured now
      if (!ready || ended || !area.w || (event.pointerType === "mouse" && event.button !== 0)) { return; }
      event.preventDefault();
      try {
        pad.setPointerCapture(event.pointerId);
      } catch (error) {
        return;                                          // a pointer that has ended already
      }
      var first = point(event);
      active = { id: event.pointerId, stroke: { points: [first], colour: COLOURS[pen.colour][1],
        width: pen.eraser ? ERASER : WIDTHS[pen.width][1], eraser: pen.eraser } };
      strokes.push(active.stroke);
      segment(active.stroke, [first]);
    });
    pad.addEventListener("pointermove", function (event) {
      if (!active || event.pointerId !== active.id) { return; }
      event.preventDefault();
      var events = typeof event.getCoalescedEvents === "function" ? event.getCoalescedEvents() : [];
      if (!events.length) { events = [event]; }
      var points = active.stroke.points, from = points[points.length - 1];
      var added = events.map(point);
      added.forEach(function (p) { points.push(p); });
      segment(active.stroke, [from].concat(added));
    });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach(function (type) {
      pad.addEventListener(type, function (event) {
        if (active && event.pointerId === active.id) { active = null; }
      });
    });

    // --- Done, Cancel, the end ----------------------------------------------------------------------------
    // With a picture: the area's ratio around the picture at its natural size, at most 2000 px a side.
    function withPicture() {
      var natural = sizeOf(picture), outW = natural.w, outH = natural.h;
      if (outW / outH < ratio) { outW = outH * ratio; } else { outH = outW / ratio; }
      var cap = Math.min(1, MAX_SIDE / Math.max(outW, outH));
      var out = document.createElement("canvas");
      out.width = Math.max(1, Math.round(outW * cap));
      out.height = Math.max(1, Math.round(outH * cap));
      var context = out.getContext("2d");
      white(context, out);
      drawPicture(context, picture, out.width, out.height);
      var top = document.createElement("canvas");
      top.width = out.width;
      top.height = out.height;
      paint(top.getContext("2d"), strokes, out.width, out.height, 0, 0, 1, "out");
      context.drawImage(top, 0, 0);
      return out;
    }
    function done() {
      if (!ready || ended) { return; }
      var size = { w: area.w || REFERENCE, h: area.h || Math.round(REFERENCE / ratio) };
      var canvas = picture ? withPicture()
        : render(strokes, size.w, size.h, null, Math.min(area.dpr || 1, MAX_SIDE / Math.max(size.w, size.h)));
      var list = copyAll(strokes), onDone = o.onDone;
      end(false);
      if (typeof onDone === "function") { onDone(canvas, list, size); }
    }
    function end(cancel) {
      if (ended) { return; }
      ended = true;
      active = null;
      if (observer) { observer.disconnect(); observer = null; }
      if (current === handle) { current = null; }
      var frame = window.hubFrame;
      if (frame && frame.isOpen(NAME) && body && win.parentNode === body) { frame.close(NAME); }
      if (cancel && typeof o.onCancel === "function") { o.onCancel(); }
    }
    function start() {
      body = win.parentNode;
      if (typeof window.ResizeObserver === "function") {
        observer = new window.ResizeObserver(function () { fit(); });
        observer.observe(body || win);
      }
      collapse();                                        // a selection left from an earlier window goes
      fit();
      if (!o.background) { return; }
      pictureOf(o.background).then(function (found) {
        if (ended) { return; }
        if (found) {
          var size = sizeOf(found);
          picture = found;
          ratio = clampRatio(size.w / size.h);
          area.w = 0;
          fit();
        }
        ready = true;
      });
    }
    var handle = { win: win, end: end, start: start, strokes: function () { return copyAll(strokes); } };
    return handle;
  }

  function open(options) {
    var o = options || {};
    if (!window.hubFrame || typeof window.hubFrame.open !== "function") {
      throw new Error("hubSketch: pemacs-frame.js is not loaded");
    }
    if (current) { current.end(true); }
    var drawing = session(o);
    current = drawing;
    window.hubFrame.open(NAME, { kind: "float", title: typeof o.title === "string" && o.title ? o.title : TITLE,
      mount: drawing.win, onClose: function () { drawing.end(true); } });
    drawing.start();
    return Object.freeze({ close: function () { drawing.end(false); }, strokes: drawing.strokes });
  }

  window.hubSketch = Object.freeze({ open: open, render: render, toUrl: toUrl, COLOURS: COLOURS, WIDTHS: WIDTHS });
}());
