// rooms/hub2/www/files/files.js — the file browser's drag and its select
// mode, loaded with <script src> only. Every action here also has a form
// or a menu (Move, Move up, Move down, the bulk bar), so a phone and a page
// without script lose nothing.
// - Drag a row (a mouse's drag and drop) onto a folder row or a
//   breadcrumb: the file or folder moves into that folder. In "Your
//   order" (the list's data-order="own"), dropping a file onto a file, or
//   a folder onto the top edge of a folder, puts it before that one. Each
//   drop is one POST to /hub/files/order (kind, id, into, before) asking
//   for JSON; the page loads again after, or shows the hub's sentence.
// - Select mode (the bar #batch): "Select all" ticks every row and the bar
//   counts what is ticked.
// Text reaches the page only through textContent.
"use strict";

(function () {
  var TYPE = "application/x-hub-item";
  var dragged = null;

  function words() {
    return (window.hub && window.hub.words) || {};
  }

  function rowOf(node) {
    return node && node.closest ? node.closest("li.row[data-kind]") : null;
  }

  function list() {
    return document.querySelector("ul.file-list[data-dropzone]");
  }

  function clearMarks() {
    Array.prototype.forEach.call(document.querySelectorAll(".drop-into, .drop-before, .drop-target"),
      function (element) {
        element.classList.remove("drop-into", "drop-before", "drop-target");
      });
  }

  // What a drop on `event.target` would do: {into, before, mark, how}.
  function plan(event) {
    var crumb = event.target.closest ? event.target.closest("a[data-drop-folder]") : null;
    if (crumb) {
      return { into: crumb.getAttribute("data-drop-folder"), before: "", mark: crumb, how: "drop-target" };
    }
    var row = rowOf(event.target);
    var here = list();
    if (!row || !here || !dragged || row.getAttribute("data-id") === dragged.id &&
        row.getAttribute("data-kind") === dragged.kind) {
      return null;
    }
    var own = here.getAttribute("data-order") === "own";
    var kind = row.getAttribute("data-kind");
    var folder = here.getAttribute("data-folder") || "";
    if (kind === "folder") {
      var box = row.getBoundingClientRect();
      var top = event.clientY - box.top < box.height / 4;
      if (own && dragged.kind === "folder" && top) {
        return { into: folder, before: row.getAttribute("data-id"), mark: row, how: "drop-before" };
      }
      return { into: row.getAttribute("data-id"), before: "", mark: row, how: "drop-into" };
    }
    if (own && dragged.kind === "doc") {
      return { into: folder, before: row.getAttribute("data-id"), mark: row, how: "drop-before" };
    }
    return null;
  }

  function send(target) {
    var body = new URLSearchParams();
    body.set("kind", dragged.kind);
    body.set("id", dragged.id);
    body.set("into", target.into);
    body.set("before", target.before);
    return fetch("/hub/files/order", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json" },
      body: body.toString()
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (answer) {
        if (response.ok && answer.ok) {
          window.location.reload();
          return;
        }
        window.hub.setText("files-said", answer.sentence || words().refused || "Refused.", true);
      });
    }, function () {
      window.hub.setText("files-said", words().noAnswer || "No answer.", true);
    });
  }

  function setUpDrag() {
    var here = list();
    if (!here) {
      return;
    }
    here.addEventListener("dragstart", function (event) {
      var row = rowOf(event.target);
      if (!row || event.target.closest(".row-menu")) {
        return;
      }
      dragged = { kind: row.getAttribute("data-kind"), id: row.getAttribute("data-id") };
      row.classList.add("dragging");
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData(TYPE, dragged.kind + ":" + dragged.id);
    });
    here.addEventListener("dragend", function (event) {
      var row = rowOf(event.target);
      if (row) {
        row.classList.remove("dragging");
      }
      clearMarks();
      dragged = null;
    });
    document.addEventListener("dragover", function (event) {
      if (!dragged) {
        return;
      }
      var target = plan(event);
      clearMarks();
      if (target) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        target.mark.classList.add(target.how);
      }
    });
    document.addEventListener("drop", function (event) {
      if (!dragged) {
        return;
      }
      var target = plan(event);
      clearMarks();
      if (target) {
        event.preventDefault();
        send(target);
      }
    });
  }

  function setUpSelect() {
    var bar = document.getElementById("batch");
    if (!bar) {
      return;
    }
    var boxes = document.querySelectorAll('input[name="item"][form="batch"]');
    var all = bar.querySelector("[data-select-all]");
    var picked = bar.querySelector("[data-picked]");
    function count() {
      var n = Array.prototype.filter.call(boxes, function (box) { return box.checked; }).length;
      if (picked) {
        picked.textContent = n ? n + (n === 1 ? " item ticked." : " items ticked.") :
          "Tick files and folders, then move or delete them.";
      }
    }
    if (all && boxes.length) {
      all.hidden = false;
      all.addEventListener("click", function () {
        var every = Array.prototype.every.call(boxes, function (box) { return box.checked; });
        Array.prototype.forEach.call(boxes, function (box) { box.checked = !every; });
        count();
      });
    }
    Array.prototype.forEach.call(boxes, function (box) {
      box.addEventListener("change", count);
    });
  }

  function setUp() {
    setUpDrag();
    setUpSelect();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setUp);
  } else {
    setUp();
  }
})();
