// rooms/hub2/www/pemacs/pemacs-bar-menu.js — the View tab's menu of the viewer page.
// The eleven rare vendored buttons are always hidden (pemacs-bar.css), so every one is listed here.
// View (#hubGear) opens the anchored window "gear" (title "View", 280 px; a sheet on the phone), in this order:
//   Manage Pages, Find, Previous Page, Next Page, Page [n] of N (Enter sends the page's label), Zoom Out, Zoom In,
//   Zoom [select], Print, Download, Viewer Menu …; a line; Undo and Redo (they click #hubUndo and #hubRedo). Clicks go
//   to the hidden vendored button or the viewer's event bus. A chosen entry closes the menu. Registers bar.menu.
// window.hubBarMenu (frozen): open(), close(), isOpen(). Reads at call time: hubViewer, hubFrame, hubPages.make,
//   hubBar.openTab. Nothing stored; createElement and textContent only; no listener on window or document; ES2017.
(function () {
  "use strict";

  var hub = window.hubViewer;
  if (!hub) { return; }

  var TITLE = "View";
  // id, the entry's words, how it acts (click, a bus event, the page row or the zoom row).
  var TOOLS = [
    ["viewsManagerToggleButton", "Manage Pages", "click"],
    ["viewFindButton", "Find", "click"],
    ["previous", "Previous Page", "previouspage"],
    ["next", "Next Page", "nextpage"],
    ["pageNumber", "Page", "page"],
    ["zoomOutButton", "Zoom Out", "zoomout"],
    ["zoomInButton", "Zoom In", "zoomin"],
    ["scaleSelect", "Zoom", "zoom"],
    ["printButton", "Print", "print"],
    ["downloadButton", "Download", "download"],
    ["secondaryToolbarToggleButton", "Viewer Menu …", "click"]];
  var state = { page: null };

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) { element.setAttribute(name, attributes[name]); });
    element.textContent = text || "";
    return element;
  }
  function byId(id) { return document.getElementById(id); }
  function frame() { return window.hubFrame; }
  function dispatch(name, value) {
    var bus = hub.bus();
    if (bus) { bus.dispatch(name, value === undefined ? { source: window } : { source: window, value: value }); }
  }

  function isOpen() { return !!frame() && frame().isOpen("gear"); }
  function close() { if (isOpen()) { frame().close("gear"); } }
  function entry(parent, words, work) {
    var button = make("button", { type: "button", "class": "hub-action hub-gear-entry" }, words);
    button.addEventListener("click", function () { work(); close(); });
    return parent.appendChild(make("div", { "class": "hub-gear-row" })).appendChild(button);
  }
  function clicker(id) { return function () { var element = byId(id); if (element) { element.click(); } }; }
  function pageRow(parent) {
    var app = hub.app(), count = app && app.pagesCount ? app.pagesCount : 1;
    var row = make("form", { "class": "hub-gear-row" });
    var field = make("input", { id: "hubGearPage", type: "number", min: "1", max: String(count), inputmode: "numeric", "data-hub-own": "" });
    field.value = app && app.page ? String(app.page) : "1";
    // Enter submits the row; the viewer reads a text as a page label first, so the page's own label is sent.
    row.addEventListener("submit", function (event) {
      var n = Number(field.value), view = null;
      event.preventDefault();
      if (!(n >= 1 && n <= count && Math.floor(n) === n)) { return; }
      view = app && app.pdfViewer ? app.pdfViewer.getPageView(n - 1) : null;
      dispatch("pagenumberchanged", view && view.pageLabel ? view.pageLabel : String(n));
    });
    row.appendChild(make("label", { "for": "hubGearPage" }, "Page"));
    row.appendChild(field);
    row.appendChild(make("span", {}, "of " + count));
    state.page = field;
    return parent.appendChild(row);
  }
  function zoomRow(parent) {
    var scale = byId("scaleSelect"), row = make("p", { "class": "hub-gear-row" }), choice = make("select", { id: "hubGearZoom" });
    if (scale) {
      Array.prototype.forEach.call(scale.options, function (option) {
        if (option.value === "custom") { return; }
        choice.appendChild(make("option", { value: option.value }, option.textContent.trim() || option.value));
      });
      choice.value = scale.value;
    }
    choice.addEventListener("change", function () { dispatch("scalechanged", choice.value); });
    row.appendChild(make("label", { "for": "hubGearZoom" }, "Zoom"));
    row.appendChild(choice);
    return parent.appendChild(row);
  }
  function undoEntries(parent) {
    [["hubUndo", "Undo", "undo"], ["hubRedo", "Redo", "redo"]].forEach(function (pair) {
      var source = byId(pair[0]), button;
      if (!source) { return; }
      button = entry(parent, pair[1], clicker(pair[0]));
      button.setAttribute("data-hub-action", pair[2]);
      button.disabled = source.disabled;
      button.title = source.title;
    });
  }
  function onPageChanging(event) {
    if (state.page && event && event.pageNumber) { state.page.value = String(event.pageNumber); }
  }
  function content() {
    var box = make("div", { id: "hubGearMenu", "class": "hub-gear-menu" });
    TOOLS.forEach(function (tool) {
      if (tool[2] === "click") { entry(box, tool[1], clicker(tool[0])); }
      else if (tool[2] === "page") { pageRow(box); }
      else if (tool[2] === "zoom") { zoomRow(box); }
      else { entry(box, tool[1], function () { dispatch(tool[2]); }); }
    });
    box.appendChild(make("hr"));
    undoEntries(box);
    return box;
  }
  function open() {
    var gear = byId("hubGear"), bus = hub.bus(), root = document.documentElement;
    if (!frame() || !gear) { return false; }
    if (frame().isOpen("barmore")) { frame().close("barmore"); }
    state.page = null;
    frame().open("gear", { kind: "anchored", title: TITLE, anchor: gear, side: "below", stored: false, width: 280,
      closeOutside: true, mount: content(), onClose: function () {
        state.page = null;
        gear.setAttribute("aria-expanded", "false");
        if (root.getAttribute("data-hub-tab-open") === "view") { root.removeAttribute("data-hub-tab-open"); }
        if (bus) { bus.off("pagechanging", onPageChanging); }
      } });
    gear.setAttribute("aria-expanded", "true");
    root.setAttribute("data-hub-tab-open", "view");
    if (bus) { bus.off("pagechanging", onPageChanging); bus.on("pagechanging", onPageChanging); }
    return true;
  }

  window.hubBarMenu = Object.freeze({ open: open, close: close, isOpen: isOpen });

  if (window.hubKeys) {
    window.hubKeys.on("bar.menu", function () {
      var bar = window.hubBar;
      return (!!bar && typeof bar.openTab === "function" && bar.openTab("view")) || isOpen() || open();
    });
  }
}());
