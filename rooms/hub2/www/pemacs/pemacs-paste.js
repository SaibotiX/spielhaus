// rooms/hub2/www/pemacs/pemacs-paste.js — Ctrl+V with a picture stamps it on the page; Paste a Picture in the Image tool.
// A text paste is left to the viewer.
// route(event), in order: left (already prevented), editable (a field has the focus: the browser's), inside (a hub
//   window or the File menu), viewer (a dialog open or a note tool on: the viewer's own paste), picture (the first
//   PNG or JPEG of clipboardData.files, then of its items: the event stops and place(file) stamps it), none.
// place(file): the Image tool on (switchannotationeditormode STAMP), the picture stamped at the view's centre
//   (switchannotationeditorparams CREATE {bitmapFile}), then the tool as before; resolves true once it stands.
// #hubPasteButton "Paste a Picture" after #editorStampAddImage reads the clipboard inside the tap (readClipboard).
// window.hubPaste (frozen): route(event), place(file) -> Promise<bool>, readClipboard() -> Promise<{blob} | {text} | null>.
// One paste listener on window (capture). Reads hubViewer (app, bus, say), pdfjsLib. Nothing stored; ES2017.

(function () {
  "use strict";

  var WAIT_MS = 5000, STEP_MS = 100;
  var FIELD_FREE = ["button", "checkbox", "radio", "range", "color", "file", "submit", "reset", "image"];
  var INSIDE = ".hub-panel, #hubPages";
  var FAILED = "Not placed: use the Image tool's Add Image.";
  var NO_PICTURE = "No picture to paste.";

  function hub() { return window.hubViewer || null; }
  function app() { var h = hub(); return h ? h.app() : (window.PDFViewerApplication || null); }
  function bus() { var a = app(); return a && a.eventBus ? a.eventBus : null; }
  function kinds() { return window.pdfjsLib ? window.pdfjsLib.AnnotationEditorType : null; }
  function say(words, kind) { var h = hub(); if (h) { h.say(words, kind); } }
  function element(node) { return !node ? null : node.nodeType === 1 ? node : (node.parentElement || null); }
  function isField(el) {
    if (!el) { return false; }
    if (el.tagName === "INPUT") { return FIELD_FREE.indexOf((el.type || "").toLowerCase()) === -1; }
    return el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable === true;
  }
  function make(tag, attributes, text) {
    var made = document.createElement(tag);
    Object.keys(attributes).forEach(function (name) { made.setAttribute(name, attributes[name]); });
    made.textContent = text || "";
    return made;
  }

  // --- the picture rules ----------------------------------------------------------------------------------------

  function pickType(types) {
    var list = Array.prototype.slice.call(types || []);
    if (list.indexOf("image/png") >= 0) { return "image/png"; }
    return list.indexOf("image/jpeg") >= 0 ? "image/jpeg" : null;
  }
  function fromData(data) {
    var list = Array.prototype.slice.call(data && data.files ? data.files : []), i, file = null;
    Array.prototype.forEach.call(data && data.items ? data.items : [], function (item) { if (item.kind === "file") { list.push(item); } });
    for (i = 0; i < list.length && !file; i += 1) {
      if (pickType([list[i].type]) === list[i].type) { file = list[i] instanceof Blob ? list[i] : list[i].getAsFile(); }
    }
    return file || null;
  }
  // Inside a tap only: the first PNG or JPEG of the clipboard, else its text, else null.
  function readClipboard() {
    var board = navigator.clipboard;
    if (!board || typeof board.read !== "function") { return Promise.resolve(null); }
    return board.read().then(function (items) {
      var item = items && items[0], type = item ? pickType(item.types) : null;
      if (!item) { return null; }
      if (type) { return item.getType(type).then(function (blob) { return { blob: blob }; }); }
      if (Array.prototype.indexOf.call(item.types || [], "text/plain") < 0) { return null; }
      return item.getType("text/plain").then(function (blob) { return blob.text(); }).then(function (text) { return { text: text }; });
    }).catch(function () { return null; });
  }

  // --- placing: the Image tool on, the stamp, the mode as before ------------------------------------------------

  function modeOf(a, stamp) {
    var viewer = a.pdfViewer;
    if (viewer && typeof viewer.annotationEditorMode === "number") { return viewer.annotationEditorMode; }
    var tool = document.getElementById("editorStampButton");
    return tool && tool.classList.contains("toggled") ? stamp : null;
  }
  function switchOn(b, mode) {
    return new Promise(function (resolve) {
      var over = false, timer = window.setTimeout(function () { finish(false); }, WAIT_MS);
      function finish(ok) {
        if (over) { return; }
        over = true;
        window.clearTimeout(timer);
        b.off("annotationeditormodechanged", changed);
        resolve(ok);
      }
      function changed(event) { if (!event || event.mode === mode) { finish(true); } }
      b.on("annotationeditormodechanged", changed);
      try { b.dispatch("switchannotationeditormode", { source: window, mode: mode }); } catch (error) { finish(false); }
    });
  }
  function until(test, ms) {
    var end = Date.now() + ms;
    return new Promise(function (resolve) {
      (function look() {
        var found = test();
        if (found || Date.now() >= end) { resolve(found || null); } else { window.setTimeout(look, STEP_MS); }
      }());
    });
  }
  // The stamp stands once the storage grew and the stamp took the focus; the focus then leaves it.
  function settled(a, b, before, size) {
    return until(function () {
      var focus = document.activeElement, storage = a.pdfDocument && a.pdfDocument.annotationStorage;
      return !!storage && storage.size > size && !!focus && typeof focus.closest === "function" && !!focus.closest(".stampEditor");
    }, WAIT_MS).then(function () {
      var focus = document.activeElement;
      if (focus && typeof focus.closest === "function" && focus.closest(".annotationEditorLayer")) { focus.blur(); }
      return modeOf(a, before) === before ? true : switchOn(b, before);
    });
  }
  function place(file) {
    var a = app(), b = bus(), lib = window.pdfjsLib;
    if (!file || !a || !b || !lib || !a.pdfDocument) { return Promise.resolve(false); }
    var STAMP = lib.AnnotationEditorType.STAMP, NONE = lib.AnnotationEditorType.NONE;
    var before = modeOf(a, STAMP), size = a.pdfDocument.annotationStorage ? a.pdfDocument.annotationStorage.size : 0;
    var ready = before === STAMP ? Promise.resolve(true) : switchOn(b, STAMP);
    return ready.then(function (on) {
      if (!on) { return false; }
      try {
        b.dispatch("switchannotationeditorparams", { source: window, type: lib.AnnotationEditorParamsType.CREATE,
          value: { bitmapFile: file } });
      } catch (error) {
        return false;
      }
      return settled(a, b, before === null ? NONE : before, size).then(function () { return true; });
    });
  }
  function stampIn(file) {
    place(file).then(function (placed) { if (!placed) { say(FAILED, "refused"); } }, function () { say(FAILED, "refused"); });
  }

  // --- the router -----------------------------------------------------------------------------------------------

  function inside(event) {
    return [element(event.target), document.activeElement].some(function (node) {
      return !!node && typeof node.closest === "function" && !!node.closest(INSIDE);
    });
  }
  function viewerTakes() {
    if (document.querySelector("dialog[open]")) { return true; }
    var t = kinds(), a = app(), viewer = a ? a.pdfViewer : null;
    var now = viewer && typeof viewer.annotationEditorMode === "number" ? viewer.annotationEditorMode : null;
    return !!t && now !== null && now !== t.NONE;
  }
  function route(event) {
    if (event.defaultPrevented === true) { return "left"; }
    if (isField(document.activeElement)) { return "editable"; }
    if (inside(event)) { return "left"; }
    if (viewerTakes()) { return "viewer"; }
    var file = fromData(event.clipboardData);
    if (!file) { return "none"; }
    event.preventDefault();
    event.stopImmediatePropagation();
    stampIn(file);
    return "picture";
  }

  // --- the button in the Image tool -----------------------------------------------------------------------------

  function pasteClicked() {
    readClipboard().then(function (found) {
      if (!found || !found.blob) { say(NO_PICTURE, "refused"); return null; }
      var blob = found.blob, end = blob.type === "image/jpeg" ? "jpg" : "png";
      stampIn(new File([blob], "pasted." + end, { type: blob.type }));
      return null;
    });
  }
  function pasteButton() {
    var add = document.getElementById("editorStampAddImage");
    if (!add || document.getElementById("hubPasteButton")) { return; }
    var button = make("button", { type: "button", id: "hubPasteButton", "class": "toolbarButton labeled", tabindex: "0",
      title: "Paste a Picture (Ctrl+V)" });
    button.appendChild(make("span", { "class": "editorParamsLabel" }, "Paste a Picture"));
    button.addEventListener("click", pasteClicked);
    add.parentNode.insertBefore(button, add.nextSibling);
  }

  window.hubPaste = Object.freeze({ route: route, place: place, readClipboard: readClipboard });
  window.addEventListener("paste", route, true);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", pasteButton);
  } else {
    pasteButton();
  }
}());
