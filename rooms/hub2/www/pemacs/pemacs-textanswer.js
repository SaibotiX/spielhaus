// rooms/hub2/www/pemacs/pemacs-textanswer.js — a question box's answer outside its rectangle and the Box window's "Next Question".
// The answer block is plain text.
// API: window.hubTextAnswer (frozen): answerBlock(box, container, state) (emptied; filled with the answer only when "revealed");
//   formTool(box, container) (through hubBoxes.addFormTool: for a question box, button#hubTextNextBox "Next Question", which
//   calls hubTextBoxes.next: a new question box below). Reads hubBoxes, hubTextBoxes. createElement and textContent only. ES2017.
(function () {
  "use strict";

  var BLOCK = "hubTextFormBlock";

  function host() { return window.hubBoxes || null; }
  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || ""; return element;
  }
  function boxById(id) { var h = host(); return h ? h.boxes().filter(function (b) { return b.id === Number(id); })[0] || null : null; }
  function isText(box) { return !!box && box.kind === "text"; }
  function answerBlock(box, container, state) {
    var fresh;
    if (!container) { return; }
    container.textContent = "";
    if (!isText(box) || state !== "revealed") { return; }
    fresh = boxById(box.id) || box;
    container.appendChild(make("p", { "class": "hub-textbox-answer-text" }, fresh.answer || ""));
  }
  function formTool(box, container) {
    var old = container ? container.querySelector("#" + BLOCK) : null, block, b;
    if (!container) { return; }
    if (old) { old.remove(); }
    if (!isText(box)) { return; }
    block = container.insertBefore(make("div", { id: BLOCK, "class": "hub-textbox-form", "data-hub-box": String(box.id) }), container.firstChild);
    b = block.appendChild(make("button", { type: "button", id: "hubTextNextBox", "class": "hub-action" }, "Next Question"));
    b.addEventListener("click", function () { var fresh = boxById(box.id); if (fresh && window.hubTextBoxes) { window.hubTextBoxes.next(fresh); } });
  }

  window.hubTextAnswer = Object.freeze({ answerBlock: answerBlock, formTool: formTool });
  if (host()) { host().addFormTool(formTool); }
}());
