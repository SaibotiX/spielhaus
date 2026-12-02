// rooms/hub2/www/pemacs/pemacs-chart-window.js — the Chart window of a chart box: the kind, the marking, the rows, the unit, how it is asked; Save, Remove, Cancel.
// No questions, no hints, no Beside.
// hubFrame.open("chart", {kind: "float", title: "Chart", mount, stored: true, esc: true, beforeClose, onClose}).
// The edit state, in order: Kind (Pie · Bars · Lines) | Mark on the Page + "Marked" / "Not Marked" (hubChartPick) |
// Pie: Hole (range 0..90 %); Bars: Vertical · Horizontal, Negative Values (tick), Known Value; Lines: Gridlines (two
// values) | Unit (% · Count · Currency · Other + the word) | the rows: Name · Values (one per series; bars and lines
// head each series with its name, colour and ×) · Colour (a pie's sector swatch) · ×, Add a Row (Add a Series for bars
// and lines; Tab in the last value adds a row) | Asked By (Pie: Taps, Typed; Bars: Drag, Typed, Ranks; Lines: Taps,
// Drawing, Typed) | div#hubChartInputs (hubChartInput.mount: Hidden Base, Set by Hand) | Save · Remove · Cancel.
// The window edits a working copy. Save checks the copy as app/pemacs/chart.py would and stores
// {version, kind, unit, unit_text, orientation, signed (bars), inner (pie), base, categories, series [{name, colour,
// values}], frame, ask} through hubChartBox.save (rows with neither name nor value left out; "" -> null; a decimal
// comma read as a point); a refusal is a short line in the window ("Not saved: ..."). Remove: hubChartBox.remove
// (one undo step), then the window closes. Cancel discards. A kind change keeps the names and values, drops the
// frame. On a phone Mark on the Page closes the sheet for the pick (the root's data-hub-chart-picking hides the other
// sheets) and opens it again after the last point or a cancel; while picking, Esc or × cancels the pick.
// The asked and revealed states (opened beside by hubChartBox): the chart's words, the key's view when revealed.
// API window.hubChartWindow (frozen): open(boxId, options) -> Promise<bool> (options.state "edit" | "asked" |
// "revealed"), close(), isOpen(), boxId(), state(), refresh(), showKey(box), picking().
// Reads hubFrame (open, close, isOpen, line), hubChartBox (data, save, remove, aspectOf, editing), hubChartPick,
// hubChartDraw, hubChartInput, hubBoxes (boxes, layerOf, layerInfo, say), hubShapes.bounds, hubSheet.phone.
// Posts nothing itself; stores nothing; one keydown listener on the rows' table. createElement and textContent only;
// style-property writes only; ES2017.

(function () {
  "use strict";

  var STATES = ["edit", "asked", "revealed"];
  var KINDS = [["pie", "Pie"], ["bars", "Bars"], ["lines", "Lines"]];
  var ASKS = { pie: [["taps", "Taps"], ["typed", "Typed"]], bars: [["drag", "Drag"], ["typed", "Typed"], ["ranks", "Ranks"]],
    lines: [["taps", "Taps"], ["draw", "Drawing"], ["typed", "Typed"]] };
  var UNITS = [["percent", "%"], ["count", "Count"], ["currency", "Currency"], ["other", "Other"]];
  var ORIENTATIONS = [["vertical", "Vertical"], ["horizontal", "Horizontal"]];
  var COLOURS = ["Blue", "Orange", "Green", "Red", "Purple", "Brown", "Pink", "Grey", "Olive", "Cyan", "Dark Blue", "Gold"];
  var CAPS = { series: 12, points: 120, sectors: 20, name: 60, unit: 20, chars: 20000 };
  var PICKING = "data-hub-chart-picking", VALUE_MAX = 1e12, LEVEL = 0.0001;   // chart.py's LEVEL
  var NO = { kind: "choose a kind.", frame: "mark the chart on the page.", known: "type the known value.",
    zero: "the known value is zero.", grid: "type two gridline values.", same: "the gridline values are equal.",
    rows: "add a row.", name: "name every row.", long: "a name is too long.", number: "a value is not a number.",
    pie: "a pie has no value below zero.", signed: "tick Negative Values.", sectors: "at most 20 sectors.",
    points: "at most 120 rows.", series: "at most 12 series.", unit: "the unit word is too long.",
    level: "the known value lies level with the zero point.", large: "the chart is too large." };
  var KNOWN_FIRST = "Type the known value first.", GRID_FIRST = "Type the two gridline values first.";
  var UPRIGHT = "Turn the page upright first.", NO_LAYER = "Turn to the box's page first.";
  var mount = null, v = null;       // the one mount; the open window {id, state, root, data, typed, ...}
  var parked = false, closingForPick = false;

  // --- small helpers ------------------------------------------------------------------------------------------------
  function make(tag, className, text, parent, props) {
    var element = document.createElement(tag);
    element.className = className || ""; element.textContent = text || "";
    Object.keys(props || {}).forEach(function (name) { element[name] = props[name]; });
    return parent ? parent.appendChild(element) : element;
  }
  function button(text, parent, fn, className) {
    var made = make("button", className || "hub-action", text, parent, { type: "button" });
    made.addEventListener("click", function (event) { event.stopPropagation(); fn(); });
    return made;
  }
  function clear(element) { while (element.firstChild) { element.removeChild(element.firstChild); } }
  function pressed(element, on) { element.setAttribute("aria-pressed", on ? "true" : "false"); }
  function copy(value) { return value === null || value === undefined ? null : JSON.parse(JSON.stringify(value)); }
  function chartBox() { return window.hubChartBox || null; }
  function pick() { return window.hubChartPick || null; }
  function phone() { return !!(window.hubSheet && window.hubSheet.phone()); }
  function boxOf(id) { var b = window.hubBoxes; return b ? b.boxes().filter(function (x) { return x.id === id; })[0] || null : null; }
  function say(text) { if (window.hubBoxes) { window.hubBoxes.say(text, "refused"); } }
  function line(text, refused) { return v && window.hubFrame ? window.hubFrame.line(v.actions || v.root, text || "", refused === true) : null; }
  function firstAsk(kind) { return ASKS[kind] ? ASKS[kind][0][0] : null; }
  function valueOf(text) {          // "" -> null, a decimal comma -> a point, a number; a text that is no number stays
    var t = text === null || text === undefined || typeof text === "number" ? text : String(text).trim(), n = Number(String(t).replace(",", "."));
    return t === undefined || t === null || t === "" ? null : typeof t === "number" || !isFinite(n) ? t : n;
  }
  function numberOf(text) { var n = valueOf(text); return typeof n === "number" ? n : null; }
  function shown(value) { return value === null || value === undefined ? "" : String(value); }
  function words(text) { return String(text || "").split(/\s+/).filter(Boolean).join(" "); }
  function toggles(parent, pairs, current, fn) {   // a row of aria-pressed toggles; answers the painter
    var made = pairs.map(function (p) { return button(p[1], parent, function () { paint(p[0]); fn(p[0]); }); });
    function paint(value) { made.forEach(function (b, k) { pressed(b, pairs[k][0] === value); }); }
    paint(current); return paint;
  }
  function row(label, parent, className) { var r = make("div", "hub-chart-field " + (className || ""), "", parent); make("span", "hub-chart-label", label, r); return r; }
  function field(id, value, parent, mode, onInput) {
    var made = make("input", "", "", parent, { type: "text", id: id, value: value });
    made.setAttribute("inputmode", mode);
    made.addEventListener("input", function () { onInput(made.value); });
    return made;
  }

  // --- the working copy ---------------------------------------------------------------------------------------------
  function working(data) {
    var d = copy(data) || { kind: null, frame: null }, base = { categories: ["", ""], series: [{ name: "", colour: 1, values: [null, null] }],
      unit: "percent", unit_text: "", orientation: "vertical", signed: false, inner: 0, base: null, ask: null };
    Object.keys(base).forEach(function (key) { if (d[key] === undefined || d[key] === null && key !== "base" || (Array.isArray(base[key]) && !(d[key] || []).length)) { d[key] = base[key]; } });
    d.series.forEach(function (s, j) {
      var values = Array.isArray(s.values) ? s.values : [];
      s.name = typeof s.name === "string" ? s.name : ""; s.colour = Number(s.colour) || (j % 12) + 1;
      s.values = d.categories.map(function (_n, i) { return values[i] === undefined ? null : values[i]; });
    });
    return d;
  }
  function typedOf(d) {             // the Known Value and Gridlines texts, from the frame
    var f = d.frame || {}, y = Array.isArray(f.y) ? f.y : [];
    return { known: f.known ? shown(f.known.value) : "", grid: [shown((y[0] || {}).value), shown((y[1] || {}).value)] };
  }
  function kept(d) {                // the row indexes with a name or a value
    return d.categories.map(function (_n, i) { return i; }).filter(function (i) {
      return words(d.categories[i]) !== "" || d.series.some(function (s) { return valueOf(s.values[i]) !== null; }); });
  }
  function frameOut(d) {            // the frame with the typed values written in
    var f = copy(d.frame);
    if (f && d.kind === "bars" && f.known) { f.known.value = numberOf(v.typed.known); }
    if (f && d.kind === "lines" && Array.isArray(f.y)) { f.y.forEach(function (ref, k) { if (ref) { ref.value = numberOf(v.typed.grid[k]); } }); }
    return f;
  }
  function outgoing(d) {            // app/pemacs/chart.py's canonical shape
    var rows = kept(d), out = { version: 1, kind: d.kind, unit: d.unit, unit_text: d.unit === "other" ? words(d.unit_text) : "" };
    if (d.kind === "bars") { out.orientation = d.orientation; out.signed = !!d.signed; }
    if (d.kind === "pie") { out.inner = Math.round((Number(d.inner) || 0) * 10000) / 10000; }
    out.base = typeof d.base === "number" && isFinite(d.base) ? d.base : null;
    out.categories = rows.map(function (i) { return words(d.categories[i]); });
    out.series = (d.kind === "pie" ? d.series.slice(0, 1) : d.series).map(function (s) {
      return { name: words(s.name), colour: s.colour, values: rows.map(function (i) { return valueOf(s.values[i]); }) }; });
    out.frame = frameOut(d);
    out.ask = ASKS[d.kind] && ASKS[d.kind].some(function (w) { return w[0] === d.ask; }) ? d.ask : firstAsk(d.kind);
    return out;
  }
  function unfit(d) {               // chart.py's checks before the store: the reason, or ""
    var out, values = [], grid;
    if (!d.kind) { return NO.kind; }
    if (!d.frame) { return NO.frame; }
    if (d.kind === "bars") { if (numberOf(v.typed.known) === null) { return NO.known; } if (numberOf(v.typed.known) === 0) { return NO.zero; } }
    if (d.kind === "lines") {
      grid = v.typed.grid.map(numberOf);
      if (grid[0] === null || grid[1] === null) { return NO.grid; }
      if (grid[0] === grid[1]) { return NO.same; }
    }
    out = outgoing(d);
    if (!out.categories.length) { return NO.rows; }
    if (out.categories.some(function (n) { return n === ""; })) { return NO.name; }
    if (out.categories.concat(out.series.map(function (s) { return s.name; })).some(function (n) { return n.length > CAPS.name; })) { return NO.long; }
    if (d.kind === "pie" && out.categories.length > CAPS.sectors) { return NO.sectors; }
    if (out.categories.length > CAPS.points) { return NO.points; }
    if (out.series.length > CAPS.series) { return NO.series; }
    if (out.unit_text.length > CAPS.unit) { return NO.unit; }
    out.series.forEach(function (s) { values = values.concat(s.values); });
    if (values.some(function (x) { return x !== null && (typeof x !== "number" || Math.abs(x) > VALUE_MAX); })) { return NO.number; }
    if (values.some(function (x) { return x !== null && x < 0; })) { if (d.kind === "pie") { return NO.pie; } if (d.kind === "bars" && !d.signed) { return NO.signed; } }
    if (d.kind === "bars" && level(out.frame, out.orientation)) { return NO.level; }
    if (textLength(out) > CAPS.chars) { return NO.large; }
    return "";
  }
  function r4(x) { return Math.round(Number(x) * 10000) / 10000; }
  function level(f, orientation) {  // chart.py's _frame: the known point level with the origin on the value axis
    var axis = orientation === "vertical" ? 1 : 0, at = f && f.known && Array.isArray(f.known.at) ? f.known.at : null;
    if (!at || !Array.isArray(f.origin)) { return false; }
    return Math.abs(r4(at[axis]) - r4(f.origin[axis])) <= LEVEL + 1e-9;
  }
  function textLength(out) {        // chart.py's dumps() length: JSON.stringify's, a non-ASCII unit written as \uXXXX
    var text = JSON.stringify(out), extra = 0, k;
    for (k = 0; k < text.length; k += 1) { if (text.charCodeAt(k) > 0x7f) { extra += 5; } }
    return text.length + extra;
  }

  // --- the edit state -----------------------------------------------------------------------------------------------
  function buildEdit(root) {
    var d = v.data, kind = row("Kind", root, "hub-chart-kind");
    v.paintKind = toggles(kind, KINDS, d.kind, chooseKind);
    v.markRow = make("div", "hub-chart-mark", "", root);
    button("Mark on the Page", v.markRow, markChart).id = "hubChartMark";
    v.marked = make("span", "hub-chart-marked", "", v.markRow);
    v.options = make("div", "hub-chart-options", "", root);
    v.unit = row("Unit", root, "hub-chart-unit");
    toggles(v.unit, UNITS, d.unit, function (unit) { v.data.unit = unit; v.word.hidden = unit !== "other"; sum(); });
    v.word = field("hubChartUnitWord", d.unit_text || "", v.unit, "text", function (text) { v.data.unit_text = text; });
    v.word.setAttribute("aria-label", "Unit Word"); v.word.maxLength = CAPS.unit; v.word.hidden = d.unit !== "other";
    v.table = make("div", "hub-chart-table", "", root);
    v.askRow = row("Asked By", root, "hub-chart-ask");
    v.ask = make("select", "", "", v.askRow, { id: "hubChartAsk" });
    v.ask.setAttribute("aria-label", "Asked By");
    v.ask.addEventListener("change", function () { v.data.ask = v.ask.value; });
    v.inputs = make("div", "", "", root, { id: "hubChartInputs" });
    v.actions = make("div", "hub-chart-actions", "", root); v.actions.setAttribute("data-hub-sheet-actions", "");
    button("Save", v.actions, save, "hub-action primary").id = "hubChartSave";
    var remove = button("Remove", v.actions, removeChart); remove.id = "hubChartRemove";
    remove.disabled = !(chartBox() && chartBox().data(v.id));
    button("Cancel", v.actions, close).id = "hubChartCancel";
    fillKind();
  }
  function fillKind() {             // everything the kind decides
    var kind = v.data.kind;
    v.paintKind(kind); fillOptions(); fillTable(); fillAsk();
    v.marked.textContent = v.data.frame ? "Marked" : "Not Marked";
    v.markRow.hidden = v.unit.hidden = v.askRow.hidden = !kind;
  }
  function fillOptions() {
    var box = v.options, d = v.data, hole, range, percent, tick, negative, grid;
    clear(box);
    if (d.kind === "pie") {
      hole = row("Hole", box);
      range = make("input", "", "", hole, { type: "range", min: "0", max: "90", step: "5", value: String(Math.round((Number(d.inner) || 0) * 100)) });
      range.setAttribute("aria-label", "Hole");
      percent = make("span", "hub-chart-inner", range.value + " %", hole);
      range.addEventListener("input", function () { d.inner = Math.round(Number(range.value)) / 100; percent.textContent = range.value + " %"; });
    } else if (d.kind === "bars") {
      toggles(make("div", "hub-chart-orientation", "", box), ORIENTATIONS, d.orientation, function (o) { d.orientation = o; });
      tick = make("label", "hub-chart-signed", "", box);
      negative = make("input", "", "", tick, { type: "checkbox", checked: !!d.signed });
      tick.appendChild(document.createTextNode(" Negative Values"));
      negative.addEventListener("change", function () { d.signed = negative.checked; modes(); });
      field("hubChartKnownValue", v.typed.known, row("Known Value", box), "decimal", function (text) { v.typed.known = text; }).setAttribute("aria-label", "Known Value");
    } else if (d.kind === "lines") {
      grid = row("Gridlines", box);
      [0, 1].forEach(function (k) {
        field("hubChartGrid" + (k + 1), v.typed.grid[k], grid, "text", function (text) { v.typed.grid[k] = text; }).setAttribute("aria-label", "Gridline " + (k + 1));
      });
    }
    modes();
  }
  function fillAsk() {
    var select = v.ask, d = v.data, ways = ASKS[d.kind] || [];
    clear(select);
    if (!ways.some(function (w) { return w[0] === d.ask; })) { d.ask = firstAsk(d.kind); }
    ways.forEach(function (w) { make("option", "", w[1], select, { value: w[0] }); }); select.value = d.ask || "";
  }
  function modes() {                // a minus needs the text keyboard on a phone
    var d = v.data, mode = d.kind === "lines" || (d.kind === "bars" && d.signed) ? "text" : "decimal";
    v.root.querySelectorAll("input.hub-chart-value").forEach(function (one) { one.setAttribute("inputmode", mode); });
  }

  // --- the rows -----------------------------------------------------------------------------------------------------
  function input(className, value, label, parent, maxLength) {
    var made = make("input", className, "", parent, { type: "text", value: value });
    if (maxLength) { made.maxLength = maxLength; }
    made.setAttribute("aria-label", label); return made;
  }
  function swatch(colour, parent) { return make("span", "hub-chart-swatch hub-chart-c" + colour, "", parent); }
  function colourSelect(s, parent, onChange) {
    var select = make("select", "hub-chart-colour", "", parent), shownColour;
    select.setAttribute("aria-label", "Colour");
    COLOURS.forEach(function (word, k) { make("option", "", word, select, { value: String(k + 1) }); }); select.value = String(s.colour);
    shownColour = swatch(s.colour, parent);
    select.addEventListener("change", function () { s.colour = Number(select.value); shownColour.className = "hub-chart-swatch hub-chart-c" + s.colour; if (onChange) { onChange(); } });
  }
  function cross(parent, label, alone, fn) {
    var made = button("", parent, function () { fn(); fillTable(); }, "hub-action hub-chart-remove");   // the cross is the stylesheet's
    made.setAttribute("aria-label", label); made.disabled = alone;
  }
  function fillTable() {
    var box = v.table, d = v.data, pie = d.kind === "pie", table, head, body, th, adds;
    clear(box); v.sum = null;
    if (!d.kind) { return; }
    if (pie && d.series.length > 1) { d.series = d.series.slice(0, 1); }
    table = make("table", "hub-chart-series", "", box); head = make("tr", "", "", make("thead", "", "", table)); body = make("tbody", "", "", table);
    make("th", "", "Name", head);
    if (pie) {
      make("th", "", "Values", head);
      th = make("th", "hub-chart-colour-cell", "", head);
      colourSelect(d.series[0], th, fillTable);
    } else {
      d.series.forEach(function (s, j) {
        th = make("th", "hub-chart-colour-cell", "", head);
        input("hub-chart-name", s.name, "Series Name", th, CAPS.name).addEventListener("input", function (event) { s.name = event.target.value; });
        colourSelect(s, th, null);
        cross(th, "Remove the Series", d.series.length < 2, function () { d.series.splice(j, 1); });
      });
    }
    make("th", "", "", head);
    d.categories.forEach(function (name, i) {
      var tr = make("tr", "", "", body), named = input("hub-chart-name", name, "Name", make("td", "", "", tr), CAPS.name);
      named.setAttribute("data-hub-row", String(i));
      named.addEventListener("input", function () { d.categories[i] = named.value; });
      d.series.forEach(function (s) {
        var one = input("hub-chart-value", shown(s.values[i]), "Value", make("td", "", "", tr));
        one.addEventListener("input", function () { s.values[i] = valueOf(one.value); sum(); });
      });
      if (pie) { swatch(((d.series[0].colour - 1 + i) % 12) + 1, make("td", "hub-chart-colour-cell", "", tr)); }
      cross(make("td", "", "", tr), "Remove the Row", d.categories.length < 2, function () { d.categories.splice(i, 1); d.series.forEach(function (s) { s.values.splice(i, 1); }); });
    });
    table.addEventListener("keydown", tab);
    adds = make("div", "hub-chart-adds", "", box);
    button("Add a Row", adds, addRow, "hub-action hub-chart-add-row");
    if (!pie) { button("Add a Series", adds, addSeries, "hub-action hub-chart-add-series"); }
    v.sum = make("p", "hub-chart-sum", "", box);
    sum(); modes();
  }
  function addRow() {
    var d = v.data, cap = d.kind === "pie" ? "sectors" : "points";
    if (d.categories.length >= CAPS[cap]) { line("Not saved: " + NO[cap], true); return false; }
    d.categories.push(""); d.series.forEach(function (s) { s.values.push(null); });
    fillTable(); return true;
  }
  function addSeries() {
    var d = v.data;
    if (d.series.length >= CAPS.series) { line("Not saved: " + NO.series, true); return; }
    d.series.push({ name: "", colour: (d.series.length % 12) + 1, values: d.categories.map(function () { return null; }) });
    fillTable();
  }
  function tab(event) {             // Tab in the last value of the last row makes the next row
    var fields = v.table.querySelectorAll("tbody input.hub-chart-value"), d = v.data, names;
    if (event.key !== "Tab" || event.shiftKey || !fields.length || event.target !== fields[fields.length - 1]) { return; }
    if (d.categories.length >= CAPS[d.kind === "pie" ? "sectors" : "points"]) { return; }
    event.preventDefault();
    if (addRow()) { names = v.table.querySelectorAll("tbody input.hub-chart-name"); names[names.length - 1].focus(); }
  }
  function sum() {
    var d = v.data, p = v.sum, total = 0;
    if (!p) { return; }
    p.hidden = !(d.kind === "pie" && d.unit === "percent");
    d.series[0].values.forEach(function (x) { if (typeof x === "number" && isFinite(x)) { total += x; } });
    p.textContent = "Sum: " + Math.round(total * 100) / 100 + " %";
  }

  // --- the kind, Mark on the Page, Save, Remove ---------------------------------------------------------------------
  function chooseKind(kind) {
    var d = v.data;
    if (d.kind === kind) { return; }
    d.kind = kind; d.frame = null; d.ask = firstAsk(kind);
    if (kind === "pie") { d.series = d.series.slice(0, 1); }
    fillKind(); seam();
  }
  function markChart() {
    var d = v.data, id = v.id, box = boxOf(id), boxes = window.hubBoxes, values = { series: d.series.length }, grid = v.typed.grid, started;
    if (!d.kind || !box || !boxes || !pick() || picking()) { return; }
    if (d.kind === "bars") {
      if (numberOf(v.typed.known) === null) { say(KNOWN_FIRST); return; }
      values.known = { text: v.typed.known.trim(), value: numberOf(v.typed.known) };
    } else if (d.kind === "lines") {
      if (numberOf(grid[0]) === null || numberOf(grid[1]) === null) { say(GRID_FIRST); return; }
      values.grid = grid.map(function (text) { return { text: text.trim(), value: numberOf(text) }; });
    }
    if (((boxes.layerInfo(box.page) || {}).rotation || 0) !== 0) { say(UPRIGHT); return; }
    if (!boxes.layerOf(box.page)) { say(NO_LAYER); return; }
    if (phone()) { closingForPick = parked = true; sheets(false); window.hubFrame.close("chart"); }   // the page free; the copy stays
    started = pick().start(d.kind, box, values, function (frame) {
      if (v && v.id === id) { v.data.frame = frame; v.marked.textContent = "Marked"; line(""); }
      unpark(id);
    }, function () { unpark(id); });
    if (!started) { unpark(id); }
  }
  function unpark(id) { if (parked) { parked = false; sheets(true); if (v && v.id === id) { show(); } } }
  function sheets(on) { if (on) { document.documentElement.removeAttribute(PICKING); } else { document.documentElement.setAttribute(PICKING, ""); } }
  function save() {
    var view = v, cb = chartBox(), why = unfit(v.data);
    line("");
    if (why) { line("Not saved: " + why, true); return; }
    if (!cb) { return; }
    cb.save(view.id, outgoing(view.data)).then(function (answer) {
      if (v !== view) { return; }
      if (!answer || !answer.ok) { line((answer && answer.sentence) || "Not saved.", true); return; }
      v.data = working(answer.chart); v.typed = typedOf(v.data); build();
    });
  }
  function removeChart() {
    var view = v, cb = chartBox();
    if (!cb || !cb.data(view.id)) { close(); return; }
    cb.remove(view.id).then(function (answer) {
      if (v !== view) { return; }
      if (answer && answer.ok === false) { line(answer.sentence || "Not removed.", true); return; }
      close();
    });
  }

  // --- the asked and revealed states, the key on white --------------------------------------------------------------
  function buildShow(root) {
    var cb = chartBox(), data = (cb && cb.data(v.id)) || v.data;
    make("p", "hub-chart-words", window.hubChartDraw ? window.hubChartDraw.describe(data) : "", root);
    v.view = make("div", "hub-chart-view", "", root, { hidden: true });
    v.inputs = make("div", "", "", root, { id: "hubChartInputs" });
  }
  function outlineOf(box, a) {      // the box's outline in the aspect space
    var g = box.geometry, r = function (x) { return Math.round(x * 10000) / 10000; }, b, l, t, w, h;
    if (typeof g === "string") { try { g = JSON.parse(g); } catch (error) { g = {}; } }
    g = g || {};
    if (Array.isArray(g.points)) { return { type: "outline", points: g.points.map(function (p) { return [r(p[0] * a), r(p[1])]; }) }; }
    b = window.hubShapes ? window.hubShapes.bounds(g) : g; l = Number(b.l) || 0; t = Number(b.t) || 0; w = Number(b.w) || 0; h = Number(b.h) || 0;
    if (box.shape === "ellipse") { return { type: "ellipse", cx: r((l + w / 2) * a), cy: r(t + h / 2), rx: r(w / 2 * a), ry: r(h / 2) }; }
    return { type: "outline", points: [[r(l * a), r(t)], [r((l + w) * a), r(t)], [r((l + w) * a), r(t + h)], [r(l * a), r(t + h)]] };
  }
  function showKey(box) {
    var draw = window.hubChartDraw, cb = chartBox(), data, aspect, bounds;
    if (!v || !box || !draw || !cb) { return; }
    if (!v.view) { v.view = make("div", "hub-chart-view", "", v.root); }
    data = cb.data(box.id) || outgoing(v.data); aspect = cb.aspectOf(box.page) || 0.7071; bounds = draw.boundsOf(box, aspect);
    clear(v.view); v.view.hidden = false;
    v.view.appendChild(draw.svg(draw.shapes(data, aspect), bounds, { ground: true, outline: outlineOf(box, aspect) }));
    v.view.style.width = "100%";      // the height from the bounds' shape
    v.view.style.aspectRatio = Math.max(bounds.w, 0.0001) + " / " + Math.max(bounds.h, 0.0001);
    v.keyShown = true;
  }

  // --- the window -----------------------------------------------------------------------------------------------------
  function seam() {                 // hubChartInput's tools in the edit state (Hidden Base, Set by Hand)
    var view = v, div = v.inputs, box = boxOf(v.id), edit;
    if (!div) { return; }
    clear(div);
    edit = v.state === "edit" ? { data: v.data, changed: function () { if (v === view) { fillTable(); } } } : null;
    try { if (window.hubChartInput && box) { window.hubChartInput.mount(div, box, v.state, edit); } } catch (error) { clear(div); }
    div.hidden = !div.firstChild;
  }
  function build() {
    var box = boxOf(v.id);
    clear(v.root); v.actions = v.view = null;
    if (v.state === "edit") { buildEdit(v.root); } else { buildShow(v.root); }
    seam();
    if (v.state === "revealed" && box && v.keyShown) { showKey(box); }
  }
  function show() {
    window.hubFrame.open("chart", { kind: "float", title: "Chart", mount: mount, stored: true, esc: true, beforeClose: beforeClose, onClose: ended });
  }
  function beforeClose(answer) {
    if (closingForPick) { answer(true); return; }                 // the phone's sheet closing for a pick
    if (picking()) { pick().cancel(); answer(false); return; }      // Esc or × cancels the pick; a second closes
    answer(true);                                                   // Cancel discards the copy
  }
  function ended() {                // the frame's onClose
    var view = v;
    if (closingForPick) { closingForPick = false; return; }         // the copy and the box id stay for the reopen
    v = null; parked = false; sheets(true);
    if (picking()) { pick().cancel(); }
    if (view && view.state === "edit" && chartBox()) { chartBox().editing(null); }
    if (mount) { clear(mount); }
  }
  function open(boxId, options) {
    var id = Number(boxId), o = options || {}, state = STATES.indexOf(o.state) !== -1 ? o.state : "edit", cb = chartBox();
    if (!window.hubFrame || !cb || !boxOf(id)) { return Promise.resolve(false); }
    if (v && v.id === id && v.state === state && isOpen()) { if (!parked) { show(); } return Promise.resolve(true); }
    if (picking()) { parked = false; sheets(true); pick().cancel(); }
    if (v && v.state === "edit") { cb.editing(null); }
    mount = mount || make("div", "hub-chart-window");
    v = { id: id, state: state, root: mount, data: working(cb.data(id)), keyShown: false };
    v.typed = typedOf(v.data);
    if (state === "edit") { cb.editing(id); }
    build(); show();
    return Promise.resolve(true);
  }
  function close() {
    if (parked) { ended(); return Promise.resolve(true); }          // the sheet is already closed for a pick
    return window.hubFrame ? window.hubFrame.close("chart") : Promise.resolve(false);
  }
  function isOpen() { return !!v && (parked || !!(window.hubFrame && window.hubFrame.isOpen("chart"))); }
  function picking() { return !!(pick() && pick().active()); }
  function refresh() {
    var cb = chartBox();
    if (!v || !cb) { return; }
    v.data = working(cb.data(v.id)); v.typed = typedOf(v.data); build();
  }

  window.hubChartWindow = Object.freeze({ open: open, close: close, isOpen: isOpen, refresh: refresh, showKey: showKey,
    picking: picking, boxId: function () { return v ? v.id : null; }, state: function () { return v ? v.state : null; } });
}());
