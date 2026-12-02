/* rooms/ai/www/settings/settings.js — the Settings tab's script: while a
   download runs, the Claude Code, PDF helper and login lines are refreshed
   every 3 s from /ai/api/status (the server builds the same words in
   core/settingspage.py). The page works without it (reload to see the
   progress). Classic script; text is set with textContent only. */
(function () {
  "use strict";

  var EVERY = 3000;

  function fetchWords(install, label, totalMb) {
    var fetchState = install.fetch || {};
    if (install.verified) {
      return label + ": fetched and verified.";
    }
    if (fetchState.state === "fetching" || fetchState.state === "verifying") {
      var got = Math.floor((Number(fetchState.bytes) || 0) / 1000000);
      var total = Math.floor((Number(fetchState.total) || 0) / 1000000) || totalMb;
      return label + ": being fetched, " + got + " of " + total + " MB.";
    }
    if (fetchState.state === "failed") {
      return label + ": the last fetch failed: " + (fetchState.error || "no reason given");
    }
    if (!install.pinned) {
      return label + ": no pin is set.";
    }
    return label + ": not fetched yet.";
  }

  function loginWords(login) {
    if (login === true) {
      return "Logged in to claude.ai.";
    }
    if (login === false) {
      return "Not logged in yet: open the Terminal tab, type claude and follow the steps " +
        "(it shows a link to open and asks for a code).";
    }
    return "The login state cannot be read right now.";
  }

  function busy(install) {
    var state = (install.fetch || {}).state;
    return state === "fetching" || state === "verifying";
  }

  function setText(id, text) {
    var node = document.getElementById(id);
    if (node) {
      node.textContent = text;
    }
  }

  function refresh() {
    fetch("/ai/api/status", {credentials: "same-origin", headers: {"Accept": "application/json"}})
      .then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        return response.json();
      })
      .then(function (status) {
        var claude = status.claude || {};
        var pdf = status.pymupdf || {};
        setText("aiClaudeState", fetchWords(claude, "Claude Code", 230));
        setText("aiPdfState", fetchWords(pdf, "The PDF helper", 25));
        setText("aiLogin", loginWords(status.login));
        if (busy(claude) || busy(pdf)) {
          window.setTimeout(refresh, EVERY);
        }
      }, function () { return null; });
  }

  if (document.getElementById("aiClaudeState")) {
    refresh();
  }
}());
