// rooms/hub2/www/pemacs/pemacs-insert.js — the File menu's fold "Insert blank pages after page …".
// The blank pages only, sent through pemacsStore.pdf.insertBlank (hub backend only).
// The fold (#hubBlankForm, through hubPages.section at hubPages.ready): After Page (0 = before page 1), How Many
//   (1 to 20), Insert Blank Pages. Unsaved notes and numbers outside the file are refused (hubPages.pages); the new
//   version opens at the first new page (hubViewer.address); a stale base shows the hub's sentence and a link.
// No public API. Reads: hubViewer, hubPages, pemacsStore. textContent and createElement only; ES2017.

(function () {
  "use strict";

  var hub = window.hubViewer;
  var tools = window.hubPages;
  var BLANK_MAX = 20;

  function byId(id) { return tools.element(id) || document.getElementById(id); }

  function field(id) {
    var text = byId(id).value.trim();
    return text === "" ? null : /^[0-9]{1,6}$/.test(text) ? Number(text) : NaN;
  }

  function opened(answer, page) {
    var target = hub.address(answer.version, page);
    if (!target) { hub.say(answer.sentence || "Inserted."); return; }
    if (answer.stale) {
      hub.say(answer.sentence || "Stored as version " + answer.version + ".", "refused", [tools.make("a",
        { id: "hubResultLink", "class": "hub-action", href: target }, "Open Version " + answer.version)]);
      return;
    }
    hub.say(answer.sentence || "Inserted.");
    window.location.assign(target);
  }

  function insertBlank() {
    var store = window.pemacsStore;
    if (store.backend() !== "hub") { tools.refuse("Not inserted: needs the hub."); return null; }
    var range = tools.pages(["hubBlankAfter"], 0);
    if (!range) { return null; }
    var after = range[0], count = field("hubBlankCount");
    if (!(count >= 1 && count <= BLANK_MAX)) { tools.refuse("How many: 1 to " + BLANK_MAX + "."); return null; }
    hub.say("Inserting…");
    return tools.send(function () { return store.pdf.insertBlank(after, count); }, "Not inserted: ", function (answer) {
      opened(answer, after + 1);
    });
  }

  function blankSection() {
    var form = tools.section("Insert blank pages after page …", "hubBlankForm", insertBlank);
    if (!form) { return; }
    tools.pageField(form, "hubBlankAfter", "After Page", 0);
    var count = tools.make("input", { id: "hubBlankCount", type: "number", min: "1", max: String(BLANK_MAX),
      inputmode: "numeric", "data-hub-own": "own" });
    count.value = "1";
    tools.row(form, "hubBlankCount", "How Many", count).classList.add("hub-blank-count");
    tools.submit(form, "Insert Blank Pages");
  }

  if (!hub || !tools || hub.range() !== null) { return; }
  tools.ready(blankSection);
}());
