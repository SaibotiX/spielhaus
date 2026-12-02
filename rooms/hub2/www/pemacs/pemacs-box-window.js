// rooms/hub2/www/pemacs/pemacs-box-window.js — the Box window of the selected box in edit mode (the frame window "boxes").
// Plain fields only.
// API: window.hubBoxForm (frozen): build(host), open(box, focusQuestion), close(refocus), fill(box), boxId() -> id | null,
//   put(part, text) -> bool (the text into the shown field at its caret; saved on blur or Ctrl+Enter), say(sentence).
// The host (pemacs-boxes.js): editFields(id, fields) (one undo step; words go to the whole group), split(id), setChart(id,
//   null), tools() (the addFormTool functions, called fn(box, container, "form")), deselect(), deleteSelected().
// div#hubBoxForm.hub-box-form, refilled per box; title "Box" or "Question" (a question box): Question (textarea#hubBoxQuestion),
//   Answer (textarea#hubBoxAnswerField), Hint (input#hubBoxHint); p#hubBoxGroupLine "Alone" | "In a group of N" with
//   Ungroup (#hubBoxFormSplit, N > 1); "Chart …" (#hubBoxChartButton: hubChartWindow.open(id)) and "Remove the Chart"
//   (#hubBoxChartRemove, while the box has one: hubChartBox.remove(id), else the host's setChart(id, null)); the tools (#hubBoxFormTools); Delete (#hubBoxDelete); the line p.hub-line.
// A field saves on blur and on Ctrl+Enter (Enter in the Hint); a refusal puts the value back and says why; a focused field is
// never overwritten by a refill. Closing the window deselects the box unless the host closed it.
// Reads window.hubFrame, hubBoxes, hubChartWindow, hubChartBox. createElement and textContent only; no style writes. ES2017.
(function () {
  "use strict";

  var FIELDS = [["hubBoxQuestion", "question", "Question", "textarea", 500], ["hubBoxAnswerField", "answer", "Answer", "textarea", 2000],
    ["hubBoxHint", "hint", "Hint", "input", 500]];
  var ui = { form: null, box: null, closing: false, parts: {}, host: null, fields: {} };

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    if (text) { element.textContent = text; }
    return element;
  }
  function part(id) { return ui.parts[id]; }
  function boxes() { return window.hubBoxes; }
  function button(parent, id, text, work) {
    var b = parent.appendChild(make("button", { type: "button", id: id, "class": "hub-action" }, text));
    b.addEventListener("click", work); ui.parts[id] = b; return b;
  }
  // A word of the group: the box's own when it has one, else the first member's that is not empty.
  function wordOf(box, name) {
    var own = String(box[name] || "");
    if (own.trim()) { return own; }
    return boxes().groupOf(box.number).map(function (b) { return String(b[name] || ""); }).filter(function (w) { return w.trim(); })[0] || "";
  }
  function sentence(why) { part("sentence").textContent = why || ""; part("sentence").classList.toggle("hub-line-refused", !!why); }
  function save(name) {
    var f = ui.fields[name], box = ui.box, value = f.element.value, before = f.shown;
    if (!box || value === before) { return; }
    f.shown = value;
    ui.host.editFields(box.id, (function () { var o = {}; o[name] = value; return o; }())).then(function () { sentence(""); },
      function (why) { sentence("Not saved" + (why ? ": " + String(why).replace(/^Not saved:?\s*/, "") : ".")); f.element.value = before; f.shown = before; });
  }
  function buildForm() {
    var form = make("div", { id: "hubBoxForm", "class": "hub-box-form" });
    FIELDS.forEach(function (d) {
      var row = form.appendChild(make("p", { "class": "hub-box-form-row" })), input;
      row.appendChild(make("label", { "for": d[0] }, d[2]));
      input = row.appendChild(make(d[3], d[3] === "input" ? { id: d[0], type: "text", maxlength: String(d[4]) } : { id: d[0], rows: "3", maxlength: String(d[4]) }));
      ui.fields[d[1]] = { element: input, shown: "" };
      input.addEventListener("blur", function () { save(d[1]); });
      input.addEventListener("keydown", function (event) {
        var commit = event.key === "Enter" && (event.ctrlKey || event.metaKey || d[3] === "input");
        if (event.key === "Escape" || event.key === "Esc") { return; }      // the frame closes the window
        event.stopPropagation();                                           // typing never reaches the layer's keys
        if (!commit) { return; }
        event.preventDefault(); save(d[1]);
        var layer = ui.box ? boxes().layerOf(ui.box.page) : null; if (layer) { layer.focus({ preventScroll: true }); }
      });
    });
    var line = form.appendChild(make("p", { id: "hubBoxGroupLine", "class": "hub-box-group-line" }));
    ui.parts.groupWords = line.appendChild(make("span")); line.appendChild(document.createTextNode(" "));
    button(line, "hubBoxFormSplit", "Ungroup", function () { if (ui.box) { ui.host.split(ui.box.id); } });
    var chart = form.appendChild(make("p", { "class": "hub-box-chart-line" }));
    button(chart, "hubBoxChartButton", "Chart …", function () {
      if (ui.box && window.hubChartWindow && typeof window.hubChartWindow.open === "function") { window.hubChartWindow.open(ui.box.id); }
    });
    button(chart, "hubBoxChartRemove", "Remove the Chart", function () {
      var cb = window.hubChartBox, id = ui.box ? ui.box.id : null;
      if (id === null) { return; }
      Promise.resolve(cb && typeof cb.remove === "function" ? cb.remove(id) : ui.host.setChart(id, null, { step: true })).then(function (r) {
        if (r && r.ok === false) { sentence(r.sentence || "Not saved."); }
      }, function (why) { sentence(String(why)); });
    });
    ui.parts.tools = form.appendChild(make("div", { id: "hubBoxFormTools" }));
    button(form, "hubBoxDelete", "Delete", function () { ui.host.deleteSelected(); });
    ui.parts.sentence = form.appendChild(make("p", { "class": "hub-line", "aria-live": "polite" }));
    return form;
  }
  function fill(box) {
    if (!ui.form || !box) { return; }
    var members = boxes().groupOf(box.number).length, other = !ui.box || ui.box.id !== box.id;
    if (other && ui.box) { FIELDS.forEach(function (d) { if (document.activeElement === ui.fields[d[1]].element) { save(d[1]); } }); }
    ui.box = box;
    FIELDS.forEach(function (d) {
      var f = ui.fields[d[1]], value = wordOf(box, d[1]);
      if (other || document.activeElement !== f.element) { f.element.value = value; f.shown = value; }
    });
    part("groupWords").textContent = members > 1 ? "In a group of " + members : "Alone";
    part("hubBoxFormSplit").hidden = members < 2;
    part("hubBoxChartButton").parentNode.hidden = box.kind === "text";
    part("hubBoxChartRemove").hidden = !box.chart;
    part("tools").textContent = "";
    ui.host.tools().forEach(function (fn) { try { fn(box, part("tools"), "form"); } catch (error) { /* the other tools still draw */ } });
    if (other) { sentence(""); }
  }
  function titleOf(box) { return box.kind === "text" ? "Question" : "Box"; }
  function open(box, focusQuestion) {
    if (!ui.form || !box || !window.hubFrame) { return; }
    fill(box);
    window.hubFrame.open("boxes", { title: titleOf(box), mount: ui.form, onClose: function () { ui.box = null; if (!ui.closing) { ui.host.deselect(); } } });
    var layer = focusQuestion ? null : boxes().layerOf(box.page);
    if (focusQuestion && box.kind !== "text") { ui.fields.question.element.focus(); } else if (layer) { layer.focus({ preventScroll: true }); }
  }
  function close(refocus) {
    var layer = refocus && ui.box ? boxes().layerOf(ui.box.page) : null;
    if (ui.box) { FIELDS.forEach(function (d) { if (document.activeElement === ui.fields[d[1]].element) { save(d[1]); } }); }
    ui.box = null; if (!window.hubFrame || !window.hubFrame.isOpen("boxes")) { return; }
    ui.closing = true; try { window.hubFrame.close("boxes"); } finally { ui.closing = false; if (layer) { layer.focus({ preventScroll: true }); } }
  }
  function put(name, text) {
    var f = Object.prototype.hasOwnProperty.call(ui.fields, name) ? ui.fields[name] : null, el;
    if (!ui.box || !f) { return false; }
    el = f.element; el.focus();
    el.setRangeText(String(text), el.selectionStart, el.selectionEnd, "end");
    return true;
  }
  function build(host) { if (!ui.form) { ui.host = host; ui.form = buildForm(); } return ui.form; }

  window.hubBoxForm = Object.freeze({ build: build, open: open, close: close, fill: fill, boxId: function () { return ui.box ? ui.box.id : null; }, put: put, say: sentence });
}());
