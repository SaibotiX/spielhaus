// rooms/hub2/www/core/hub.js — the hub's shared script, loaded with
// <script src> only, first of all scripts. Pages work without it.
// Everything is attached with addEventListener to elements found by id or
// by a data attribute; text reaches the page only through textContent,
// never as markup.
//   data-autosubmit  a form that submits when its date field holds a full,
//                    plausible value (year 1900 or later)
//   data-confirm     a form that asks the question in the attribute first
// window.hub = {setText, words} is what the features' scripts reuse.
"use strict";

(function () {
  // Put `text` into the element with id `id` as plain text.
  // `refused` gives the element the server's refusal form (p.error[role=alert]) and takes it back after.
  function setText(id, text, refused) {
    var element = document.getElementById(id);
    if (element) {
      element.textContent = String(text);
      if (!element.hasAttribute("data-hub-class")) { element.setAttribute("data-hub-class", element.className); }
      element.className = refused ? "error" : element.getAttribute("data-hub-class");
      if (refused) { element.setAttribute("role", "alert"); } else { element.removeAttribute("role"); }
    }
    return element;
  }

  // The hub pages' one form of words (the features' scripts read them through window.hub.words).
  var WORDS = Object.freeze({
    refused: "The hub refused this; reload the page and try again.",
    noAnswer: "The hub could not be reached; check the connection.",
    loginAgain: "Please log in again."
  });

  // A full, plausible date ("2030-05-20") from the year 1900 on; a
  // desktop browser reports a half-typed year (the value "0002-05-20")
  // as a change, which must not submit.
  function plausibleDate(value) {
    var match = /^([0-9]{4})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$/
      .exec(String(value));
    return match !== null && Number(match[1]) >= 1900;
  }

  // A form with data-autosubmit goes as soon as its date field holds a
  // full, plausible value (the week's date picker); the Go button stays
  // for browsers without script.
  function autosubmit(event) {
    var form = event.target.form;
    if (form && form.hasAttribute("data-autosubmit") &&
        plausibleDate(event.target.value)) {
      if (form.requestSubmit) {
        form.requestSubmit();
      } else {
        form.submit();
      }
    }
  }

  // A form with data-confirm asks first; "Cancel" leaves everything as is.
  function confirmFirst(event) {
    var question = event.target.getAttribute("data-confirm");
    if (question && !window.confirm(question)) {
      event.preventDefault();
    }
  }

  // Delegated, so forms added later behave the same.
  document.addEventListener("change", autosubmit);
  document.addEventListener("submit", function (event) {
    if (event.target.hasAttribute && event.target.hasAttribute("data-confirm")) {
      confirmFirst(event);
    }
  });

  window.hub = { setText: setText, words: WORDS };
})();
