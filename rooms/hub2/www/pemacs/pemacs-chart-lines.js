// rooms/hub2/www/pemacs/pemacs-chart-lines.js — the answer surface "lines" of a chart box: a tap per point per series and a line drawn freehand in hubSketch.
// The Draw background is the box's bounds (no frames); Title Case labels.
// One hubChartInput.addSurface("lines", {ways: ["taps", "draw"], mount, draw, clear}) at load; no global of its own.
// mount(s) draws into s.panel: the series chips (aria-pressed; s.answer.series the chosen index), Clear the Series, in
// the way "draw" the button Draw, in the key mode (s.mode "key") Draw the Lines with one "Draw: <series>" per series.
// A tap on s.svg sets the chosen series' point s.frame.indexAt(x) to s.frame.valueAt(y). Draw: the box's bounds
// rendered by hubRegion.render(page, area) on a canvas padded to a ratio within 0.5..2, the hidden boxes there filled
// grey outside the key mode, the other series stroked through Path2D; hubSketch.open({title, background, strokes,
// onDone, onCancel}); at Done the strokes are resampled at the series' points (hubChartScore.resampleStrokes).
// Reads hubChartInput, hubChartScore, hubChartDraw, hubBoxes (boxes, stateOf), hubRegion.render, hubSketch.open.
// Pointer listeners on s.svg only; posts nothing; stores nothing; nothing encoded. createElement and textContent; ES2017.
(function () {
  "use strict";

  var TAP_PX = 10;                         // the study tap: at most 10 px between press and lift
  var MAX_RATIO = 2;                       // the sketch's MAX_RATIO: the pad's ratio stays within 1/2 and 2
  var MASK = "#8f8f9d";                    // the region's MASK: the grey of a hidden box
  var PLAIN_SIDE = 800;                    // the long side of a plain background when the page cannot be drawn
  var FALLBACK_COLOUR = "#555555";
  var WORDS = { series: "Series", clear: "Clear the Series", draw: "Draw", drawAs: "Draw: ",
    lines: "Draw the Lines", point: "Point ", base: " % of the base", tapInside: "Tap inside the chart." };
  var views = new WeakMap();               // s -> {chips, swatches, controls, final}
  var bound = new WeakMap();               // svg -> {s, down}: one set of pointer listeners per overlay svg
  var kept = new WeakMap();                // s.answer -> [strokes per series]: the drawings, page memory only

  function make(tag, className, text, parent) {
    var element = document.createElement(tag);
    if (className) { element.className = className; }
    if (text) { element.textContent = text; }
    if (parent) { parent.appendChild(element); }
    return element;
  }
  function button(text, className, parent, onClick) {
    var made = make("button", className || "hub-action", text, parent);
    made.type = "button";
    made.addEventListener("click", onClick);
    return made;
  }
  function finite(value) { return typeof value === "number" && isFinite(value); }
  function score() { return window.hubChartScore; }
  function seriesOf(s) { return Array.isArray(s.chart.series) ? s.chart.series : []; }
  function nameOf(s, j) { var one = seriesOf(s)[j] || {}; return String(one.name || WORDS.series + " " + (j + 1)); }
  function chosen(s) {
    var j = Number(s.answer.series);
    return j >= 0 && j < seriesOf(s).length ? j : 0;
  }
  // The series' values, as many as the frame's points, created on first use.
  function row(s, j) {
    var count = s.frame.xs.length, values = s.answer.values;
    if (!Array.isArray(values[j])) { values[j] = []; }
    while (values[j].length < count) { values[j].push(null); }
    return values[j];
  }
  function strokesOf(s) {
    var list = kept.get(s.answer);
    if (!list) { list = []; kept.set(s.answer, list); }
    return list;
  }
  // A tapped or drawn value rounded to a ten-thousandth of the value span of the page's height, so the key's table
  // shows tidy numbers.
  function tidy(s, value) {
    var span = Math.abs(s.frame.valueAt(1) - s.frame.valueAt(0));
    if (!finite(span) || span <= 0) { return value; }
    var places = Math.max(0, 4 - Math.floor(Math.log10(span)));
    return Number(value.toFixed(Math.min(places, 10)));
  }
  // The readout of a set point: its category (and series when there are several) and its value.
  function readout(s, j, i, value) {
    var names = Array.isArray(s.chart.categories) ? s.chart.categories : [];
    var label = String(names[i] || WORDS.point + (i + 1));
    if (seriesOf(s).length > 1) { label += ", " + nameOf(s, j); }
    var base = Number(s.chart.base), text;
    if (finite(base) && base !== 0) {
      text = score().format(value / base * 100) + WORDS.base;
    } else {
      var unit = score().unitWord(s.chart);
      text = score().format(value) + (unit ? " " + unit : "");
    }
    return label + ": " + text;
  }

  // --- the taps --------------------------------------------------------------------------------------
  function localOf(s, event) {
    var p = s.toLocal(event);
    if (!p) { return null; }
    return Array.isArray(p) ? { x: p[0], y: p[1] } : { x: p.x, y: p.y };
  }
  function tapAt(s, event) {
    var view = views.get(s);
    if (!view || view.final) { return; }
    var p = localOf(s, event), i = p ? s.frame.indexAt(p.x) : null, value = p ? s.frame.valueAt(p.y) : null;
    if (!finite(i) || i < 0 || i >= s.frame.xs.length || !finite(value)) { s.refuse(WORDS.tapInside); return; }
    var j = chosen(s);
    value = tidy(s, value);
    row(s, j)[i] = value;
    s.changed();
    s.say(readout(s, j, i, value));
  }
  function bind(s) {
    var svg = s.svg, entry = bound.get(svg);
    if (entry) { entry.s = s; return; }
    entry = { s: s, down: null };
    bound.set(svg, entry);
    svg.addEventListener("pointerdown", function (event) {
      if (event.button !== 0 || event.isPrimary === false) { entry.down = null; return; }
      entry.down = { id: event.pointerId, x: event.clientX, y: event.clientY };
    });
    svg.addEventListener("pointercancel", function () { entry.down = null; });
    svg.addEventListener("pointerup", function (event) {
      var down = entry.down;
      entry.down = null;
      if (!down || down.id !== event.pointerId) { return; }
      if (Math.hypot(event.clientX - down.x, event.clientY - down.y) > TAP_PX) { return; }
      tapAt(entry.s, event);
    });
  }

  // --- the background of Draw ------------------------------------------------------------------------
  function boundsOf(box) {
    var geometry = box.geometry;
    if (typeof geometry === "string") {
      try { geometry = JSON.parse(geometry); } catch (error) { geometry = {}; }
    }
    return window.hubChartDraw.boundsOf({ geometry: geometry }, 1);
  }
  function usable(rect) { return !!rect && finite(rect.l) && finite(rect.t) && rect.w > 0 && rect.h > 0; }
  function areaOf(box) { var found = boundsOf(box); return Promise.resolve(usable(found) ? found : { l: 0, t: 0, w: 1, h: 1 }); }
  // The area's picture as an image, or null; the blob's address is revoked as soon as the image loaded or failed.
  function pictureOf(box, area) {
    var region = window.hubRegion;
    if (!region || typeof region.render !== "function") { return Promise.resolve(null); }
    return Promise.resolve().then(function () { return region.render(box.page, area); }).then(function (blob) {
      if (!blob) { return null; }
      return new Promise(function (resolve) {
        var address = URL.createObjectURL(blob), image = new Image();
        image.onload = function () { URL.revokeObjectURL(address); resolve(image); };
        image.onerror = function () { URL.revokeObjectURL(address); resolve(null); };
        image.src = address;
      });
    }, function () { return null; });
  }
  // Every box to paint grey: the box itself and each box of its page overlapping the area that is not revealed.
  function hiddenIn(box, area) {
    var all = window.hubBoxes.boxes() || [];
    return all.filter(function (b) {
      if (b.page !== box.page) { return false; }
      if (b.id !== box.id && window.hubBoxes.stateOf(b.id) === "revealed") { return false; }
      var r = boundsOf(b);
      return r.l < area.l + area.w && r.l + r.w > area.l && r.t < area.t + area.h && r.t + r.h > area.t;
    });
  }
  // The other series' lines as one path text each: M at a run's first point, L along it, a gap starting a new run.
  function pathOf(s, j, toCanvas) {
    var values = row(s, j), d = [], open = false;
    values.forEach(function (value, i) {
      if (!finite(value)) { open = false; return; }
      var p = toCanvas(s.frame.xs[i], s.frame.yOf(value));
      d.push((open ? "L " : "M ") + p[0].toFixed(1) + " " + p[1].toFixed(1));
      if (!open) { d.push("L " + p[0].toFixed(1) + " " + p[1].toFixed(1)); }   // a lone point shows as a dot
      open = true;
    });
    return d.join(" ");
  }
  function colourOf(s, j) {
    var view = views.get(s), swatch = view ? view.swatches[j] : null;
    var colour = swatch && swatch.isConnected ? window.getComputedStyle(swatch).backgroundColor : "";
    return colour && colour !== "transparent" && colour !== "rgba(0, 0, 0, 0)" ? colour : FALLBACK_COLOUR;
  }
  // The canvas of Draw and the padded rectangle its pad stands for, in the aspect space.
  function background(s, j) {
    var box = s.box, a = Number(s.aspect) || 1;
    return areaOf(box).then(function (area) {
      return pictureOf(box, area).then(function (image) {
        var aw = area.w * a, ah = area.h, w, h;
        if (image) {
          w = image.naturalWidth || image.width; h = image.naturalHeight || image.height;
        }
        if (!w || !h) {
          image = null;
          w = aw >= ah ? PLAIN_SIDE : Math.max(1, Math.round(PLAIN_SIDE * aw / ah));
          h = aw >= ah ? Math.max(1, Math.round(PLAIN_SIDE * ah / aw)) : PLAIN_SIDE;
        }
        var pw = w, ph = h;
        if (w / h > MAX_RATIO) { ph = Math.ceil(w / MAX_RATIO); }
        if (h / w > MAX_RATIO) { pw = Math.ceil(h / MAX_RATIO); }
        var canvas = make("canvas"), context;
        canvas.width = pw; canvas.height = ph;
        context = canvas.getContext("2d");
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, pw, ph);
        var ox = (pw - w) / 2, oy = (ph - h) / 2;
        if (image) { context.drawImage(image, ox, oy, w, h); }
        if (s.mode !== "key") {
          context.fillStyle = MASK;
          hiddenIn(box, area).forEach(function (b) {
            var r = boundsOf(b);
            context.fillRect(ox + (r.l - area.l) / area.w * w, oy + (r.t - area.t) / area.h * h,
              r.w / area.w * w, r.h / area.h * h);
          });
        }
        var padded = { w: aw * pw / w, h: ah * ph / h };
        padded.x = area.l * a - (padded.w - aw) / 2;
        padded.y = area.t - (padded.h - ah) / 2;
        padded.l = padded.x; padded.t = padded.y;
        var toCanvas = function (x, y) { return [(x - padded.x) / padded.w * pw, (y - padded.y) / padded.h * ph]; };
        context.lineWidth = Math.max(2, Math.round(Math.max(pw, ph) / 300));
        context.lineJoin = "round"; context.lineCap = "round";
        seriesOf(s).forEach(function (one, k) {
          if (k === j) { return; }
          var d = pathOf(s, k, toCanvas);
          if (!d) { return; }
          context.strokeStyle = colourOf(s, k);
          context.stroke(new Path2D(d));
        });
        return { canvas: canvas, padded: padded };
      });
    });
  }
  function release(canvas) { if (canvas) { canvas.width = 0; canvas.height = 0; } }
  // Draw one series: the sketch over the background; at Done the strokes become the series' values.
  function draw(s, j) {
    var view = views.get(s);
    if (!view || view.final || !window.hubSketch || !score()) { return; }
    var token = {};
    view.pending = token;
    background(s, j).then(function (made) {
      if (view.pending !== token || view.final || (s.svg && s.svg.isConnected === false)) { release(made.canvas); return; }
      view.pending = null;
      var list = strokesOf(s);
      window.hubSketch.open({ title: WORDS.drawAs + nameOf(s, j), background: made.canvas, strokes: list[j] || [],
        onDone: function (out, strokes) {
          release(out); release(made.canvas);
          list[j] = strokes;
          var ys = score().resampleStrokes(strokes, made.padded, s.frame.xs), values = row(s, j);
          ys.forEach(function (y, i) {
            var value = finite(y) ? s.frame.valueAt(y) : null;
            if (finite(value)) { values[i] = tidy(s, value); }
          });
          s.changed();
        },
        onCancel: function () { release(made.canvas); } });
    }, function () { view.pending = null; });
  }

  // --- the panel ---------------------------------------------------------------------------------------------
  function press(s) {
    var view = views.get(s), j = chosen(s);
    if (!view) { return; }
    view.chips.forEach(function (chip, k) { chip.setAttribute("aria-pressed", k === j ? "true" : "false"); });
  }
  function mount(s) {
    if (!s.frame || !Array.isArray(s.frame.xs) || !s.panel) { return; }
    var view = { chips: [], swatches: [], controls: [], final: false, pending: null };
    views.set(s, view);
    s.answer.series = chosen(s);
    seriesOf(s).forEach(function (one, j) { row(s, j); });
    make("p", "hub-chart-chips-head", WORDS.series, s.panel);
    var chips = make("div", "hub-chart-chips", "", s.panel);
    seriesOf(s).forEach(function (one, j) {
      var chip = button("", "hub-chart-chip", chips, function () { s.answer.series = j; press(s); });
      view.swatches.push(make("span", "hub-chart-swatch hub-chart-c" + (Number(one.colour) || 1), "", chip));
      make("span", "", nameOf(s, j), chip);
      view.chips.push(chip); view.controls.push(chip);
    });
    view.controls.push(button(WORDS.clear, "", s.panel, function () {
      var j = chosen(s), values = row(s, j);
      for (var i = 0; i < values.length; i += 1) { values[i] = null; }
      strokesOf(s)[j] = [];
      s.changed();
      s.say("");
    }));
    if (s.mode === "key") {
      make("p", "hub-chart-chips-head", WORDS.lines, s.panel);
      var row2 = make("div", "hub-chart-chips", "", s.panel);
      seriesOf(s).forEach(function (one, j) {
        view.controls.push(button(WORDS.drawAs + nameOf(s, j), "", row2, function () {
          s.answer.series = j; press(s); draw(s, j);
        }));
      });
    } else if (s.way === "draw") {
      view.controls.push(button(WORDS.draw, "", s.panel, function () { draw(s, chosen(s)); }));
    }
    press(s);
    if (s.svg) { bind(s); }
  }
  function redraw(s, final) {
    var view = views.get(s);
    if (!view) { return; }
    press(s);
    if (final) {
      view.final = true; view.pending = null;
      view.controls.forEach(function (control) { control.disabled = true; });
    }
  }
  function clear(s) {
    var view = views.get(s);
    if (view) { view.final = true; view.pending = null; }
    if (s && s.answer) { kept.delete(s.answer); }
  }

  if (window.hubChartInput && typeof window.hubChartInput.addSurface === "function") {
    window.hubChartInput.addSurface("lines", { ways: ["taps", "draw"], mount: mount, draw: redraw, clear: clear });
  }
}());
