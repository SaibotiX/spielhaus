// rooms/hub2/www/pemacs/pemacs-range.js — the viewer's view of only some pages (`pages=a-b`).
// Acts only when hubViewer.range() is set: the note tools off, pages a to b cut out of the opened version with
//   pdfDocument.extractPages and opened in the same viewer; the line names the pages with a link to the whole file
//   (#hubWholeLink, hubViewer.address). Nothing is stored. No public API. createElement, textContent; ES2017.

(function () {
  "use strict";

  var DASH = "–";          // an en dash, U+2013
  var NOTES_OFF = -1;           // the viewer's AnnotationEditorType.DISABLE
  var hub = window.hubViewer;
  var range = hub && typeof hub.range === "function" ? hub.range() : null;
  if (!range) {
    return;
  }
  var cutDone = false;

  function viewer() { return window.PDFViewerApplication; }

  function span(first, last) {
    return first === last ? String(first) : first + DASH + last;
  }

  function wholeLink(page) {
    var link = document.createElement("a");
    link.id = "hubWholeLink";
    link.className = "hub-action";
    link.href = hub.address(hub.base(), page);
    link.textContent = "Open the whole document";
    return link;
  }

  function say(text, page) {
    hub.say(text, "", [wholeLink(page)]);
    var line = document.getElementById("hubStatus");
    if (line) {
      line.classList.add("hub-range-line");
    }
  }

  // A printed label, white space folded, at most 20 characters, or "".
  function label(labels, page) {
    var text = labels && labels[page - 1] ? String(labels[page - 1]) : "";
    return text.split(/\s+/).join(" ").trim().slice(0, 20);
  }

  // " (printed 20–25)" when the labels differ from the positions, else "".
  function printedPart(labels, first, last) {
    var a = label(labels, first);
    var b = label(labels, last);
    if (!a || !b || (a === String(first) && b === String(last))) {
      return "";
    }
    return " (printed " + (a === b ? a : a + DASH + b) + ")";
  }

  async function cut(app) {
    var count = app.pdfDocument.numPages;
    var first = range.first;
    if (first > count) {
      say("This file has only " + count + " pages.", 1);
      return;
    }
    var last = Math.min(range.last, count);
    var labels = await app.pdfDocument.getPageLabels().catch(function () {
      return null;
    });
    var bytes = await app.pdfDocument.extractPages([{ document: null,
      includePages: [[first - 1, last - 1]] }]);
    var words = first === last ? "page " : "pages ";
    var sentence = range.last > count
      ? "This file has " + count + " pages: " + words + span(first, last) + "."
      : (first === last ? "Page " : "Pages ") + span(first, last)
        + printedPart(labels, first, last)
        + " of this file. Open the whole document to add notes.";
    await app.open({ data: bytes });
    say(sentence, first);
  }

  function arrived(app) {
    if (cutDone) {
      // The second documentloaded: the cut pages, from their first.
      app.page = 1;
      return;
    }
    cutDone = true;
    cut(app).catch(function () {
      say("The viewer could not show only these pages.", range.first);
    });
  }

  document.addEventListener("webviewerloaded", function () {
    var options = window.PDFViewerApplicationOptions;
    if (options) {
      options.set("annotationEditorMode", NOTES_OFF);
    }
    var app = viewer();
    if (!app || !app.initializedPromise) {
      return;
    }
    app.initializedPromise.then(function () {
      if (app.eventBus) {
        app.eventBus.on("documentloaded", function () { arrived(app); });
      }
    });
  });
}());
