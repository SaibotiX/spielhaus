// rooms/hub2/www/pemacs/pemacs-sheet.js — the one phone sheet of the viewer page.
// window.hubSheet (frozen): phone() ((max-width: 699px)), onChange(fn), paint(root, parts, view) (the sheet's
//   data-hub-sheet half or full, its height button, its tab in div.hub-panel-tabs), keyboard() (the on-screen
//   keyboard's height, written as --hub-kb on <html> at every visualViewport resize and scroll).
// Called by pemacs-frame.js and pemacs-frame-places.js. createElement, textContent, style properties; ES2017.

(function () {
  "use strict";

  var PHONE = window.matchMedia("(max-width: 699px)");
  var bar = null;        // div.hub-panel-tabs, the tab bar of the open sheets
  var written = null;    // the last --hub-kb text

  function make(tag, attributes, text) {
    var element = document.createElement(tag);
    Object.keys(attributes).forEach(function (name) {
      element.setAttribute(name, attributes[name]);
    });
    element.textContent = text || "";
    return element;
  }
  function host() { return document.getElementById("mainContainer") || document.body; }
  function phone() { return PHONE.matches; }
  function onChange(fn) {
    if (typeof fn === "function") { PHONE.addEventListener("change", function () { fn(phone()); }); }
  }

  // --- the tab bar -----------------------------------------------------------------------

  function dropTab(tab) {
    if (tab.parentNode) { tab.parentNode.removeChild(tab); }
    if (bar && bar.parentNode && !bar.firstChild) { bar.parentNode.removeChild(bar); }
  }
  // The window's tab at `place.index` of `place.count`, selected or not.
  function placeTab(tab, title, place) {
    var home = host();
    bar = bar || make("div", { "class": "hub-panel-tabs", role: "tablist" });
    tab.textContent = title;
    tab.setAttribute("aria-selected", String(place.selected === true));
    if (bar.children[place.index] !== tab) {
      bar.insertBefore(tab, bar.children[place.index] || null);
    }
    while (bar.children.length > place.count) { bar.removeChild(bar.lastChild); }
    if (bar.parentNode !== home) { home.appendChild(bar); }
  }

  // --- painting a sheet --------------------------------------------------------------------

  // parts: hubPanelDrag.attach's {height, tab}; the root's data-hub-place is the painter's.
  function paint(root, parts, view) {
    if (!root || !parts) { return; }
    if (!view) {
      root.removeAttribute("data-hub-sheet");
      root.hidden = false;
      if (parts.height) { parts.height.hidden = true; }
      if (parts.tab) { dropTab(parts.tab); }
      return;
    }
    root.setAttribute("data-hub-sheet", view.full ? "full" : "half");
    root.hidden = view.hidden === true;
    if (parts.height) {
      parts.height.hidden = false;
      parts.height.textContent = view.full ? "Half height" : "Full height";
    }
    if (!parts.tab) { return; }
    if (view.tab) {
      placeTab(parts.tab, view.title || "", view.tab);
    } else {
      dropTab(parts.tab);
    }
  }

  // --- the on-screen keyboard ---------------------------------------------------------------

  // A pinch zoom shrinks the visual viewport too: no keyboard is read while the page is zoomed.
  function keyboard() {
    var view = window.visualViewport;
    if (!view || Math.abs(view.scale - 1) > 0.01) { return 0; }
    return Math.max(0, Math.round(window.innerHeight - view.height - view.offsetTop));
  }
  function writeKeyboard() {
    var text = keyboard() + "px";
    if (text !== written) {
      written = text;
      document.documentElement.style.setProperty("--hub-kb", text);
    }
  }
  if (window.visualViewport) {
    ["resize", "scroll"].forEach(function (type) {
      window.visualViewport.addEventListener(type, writeKeyboard);
    });
  }

  window.hubSheet = Object.freeze({
    phone: phone,
    onChange: onChange,
    paint: paint,
    keyboard: keyboard
  });
}());
