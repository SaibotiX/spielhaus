// rooms/hub2/www/pemacs/pemacs-terminal.js — the AI window: the hub's terminal page in an iframe, where Claude Code works
// on the open PDF (its boxes, its pages, a new file beside it).
// Frame window "ai" (title "AI"): its body is iframe.pemacs-terminal, title "AI terminal", src pemacsStore.terminalUrl()
//   ("/hub/ai/frame?doc=<id>", the ai feature's bare terminal page for the session pdf-<id>; it starts or attaches the
//   session itself). Closing the window removes the iframe; the session lives on in the AI room and opening the window
//   again attaches to it. While the window is open pemacsBoxSync polls the file's revision (active(true)), so Claude's boxes appear as it saves them.
// Only on the hub backend with the whole file open: the local backend has no hub, and a pages= view numbers its pages
//   otherwise than the boxes do. There the action does nothing and the AI tab gets no entry.
// Wires: hubKeys.on("ai.open"); hubKeys.ready -> hubBar.entry("ai", "ai.open") (the AI tab's one entry).
// window.pemacsTerminal (frozen): open() -> bool, close(), isOpen(). Reads pemacsStore, hubViewer, hubFrame, hubKeys,
//   hubBar, pemacsBoxSync at call time. No fetch, no storage; createElement only; ES2017, no optional chaining.
(function () {
  "use strict";

  var NAME = "ai", TITLE = "AI", FRAME_TITLE = "AI terminal";
  var iframe = null;

  function frame() { return window.hubFrame || null; }
  function page() { var s = window.pemacsStore; return s && typeof s.terminalUrl === "function" ? s.terminalUrl() : null; }
  function usable() { var v = window.hubViewer; return !!v && v.range() === null && page() !== null; }
  function polling(on) { var b = window.pemacsBoxSync; if (b && typeof b.active === "function") { b.active(on); } }
  function isOpen() { var f = frame(); return !!f && f.isOpen(NAME); }
  function closed() {           // the window went: the iframe with it, so the terminal page detaches
    if (iframe && iframe.parentNode) { iframe.parentNode.removeChild(iframe); }
    iframe = null;
    polling(false);
  }
  function open() {
    var f = frame();
    if (!f || !usable()) { return false; }
    if (iframe && isOpen()) { f.select(NAME); return true; }
    iframe = document.createElement("iframe");
    iframe.className = "pemacs-terminal";
    iframe.title = FRAME_TITLE;
    iframe.src = page();
    f.open(NAME, { title: TITLE, mount: iframe, onClose: closed });
    polling(true);
    return true;
  }
  function close() { var f = frame(); if (f && isOpen()) { f.close(NAME); } }

  function wire() {
    var keys = window.hubKeys;
    if (!keys) { return; }
    if (typeof keys.on === "function") { keys.on("ai.open", function () { return open(); }); }
    if (typeof keys.ready === "function") {
      keys.ready(function () {
        var bar = window.hubBar;
        if (usable() && bar && typeof bar.entry === "function") { bar.entry("ai", "ai.open"); }
      });
    }
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", wire); } else { wire(); }

  window.pemacsTerminal = Object.freeze({ open: open, close: close, isOpen: isOpen });
}());
