// rooms/hub2/www/pemacs/pemacs-notice.js — the viewer's status line closes itself.
// Watches p#hubStatus (hubViewer.say makes it): a plain finished sentence hides after seconds(); one ending in an
//   ellipsis waits; a refused line or one with actions gets button.hub-status-close and stays.
// seconds(): `notice_seconds` of the shortcuts answer (hubKeys.ready), 4 until it comes.
// window.hubNotice (frozen): seconds(), setSeconds(n), apply(values), armed(), hide(). ES2017.

(function () {
  "use strict";

  var DEFAULT_SECONDS = 4;        // until the answer comes (the definition's default)
  var ELLIPSIS = /(…|\.\.\.)$/;

  var st = { seconds: DEFAULT_SECONDS, line: null, watcher: null, timer: null,
    close: null };

  // --- the seconds ------------------------------------------------------------

  function seconds() {
    return st.seconds;
  }

  function readSeconds(answer) {
    var value = answer && typeof answer === "object" ? answer.notice_seconds : undefined;
    if (typeof value === "number" && Number.isInteger(value) && value >= 0) {
      st.seconds = value;
    }
  }

  if (window.hubKeys && typeof window.hubKeys.ready === "function") {
    window.hubKeys.ready(readSeconds);
  }
  // A saved "Seconds a notice stays" (the bar's fold) applies at once: setSeconds(n), or apply(values) with
  // the fold's answer (the row's name is known here alone; the bar's script types no setting's name).
  function setSeconds(value) { readSeconds({ notice_seconds: Number(value) }); }
  function apply(values) {
    if (values && values.saved_notice_seconds !== undefined) { setSeconds(values.saved_notice_seconds); }
  }

  // --- the timer ----------------------------------------------------------------

  function clearTimer() {
    if (st.timer !== null) {
      window.clearTimeout(st.timer);
      st.timer = null;
    }
  }

  function armed() {
    return st.timer !== null;
  }

  function hide() {
    clearTimer();
    if (st.line) {
      st.line.hidden = true;
    }
  }

  function startTimer() {
    clearTimer();
    var wait = seconds();
    if (wait > 0) {
      st.timer = window.setTimeout(function () {
        st.timer = null;
        if (st.line) {
          st.line.hidden = true;
        }
      }, wait * 1000);
    }
  }

  // --- reading the line -----------------------------------------------------------

  // The line's own sentence: its direct text, without the actions' words.
  function sentence(line) {
    var text = "";
    Array.prototype.forEach.call(line.childNodes, function (node) {
      if (node.nodeType === 3) {
        text += node.nodeValue;
      }
    });
    return text.trim();
  }

  function hasActions(line) {
    return line.querySelector("a, button:not(.hub-status-close)") !== null;
  }

  function closeButton() {
    if (!st.close) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "hub-status-close";
      button.textContent = "×";
      button.title = "Hide";
      button.setAttribute("aria-label", "Hide");
      button.addEventListener("click", function () { hide(); });
      st.close = button;
    }
    return st.close;
  }

  function dropClose(line) {
    if (st.close && st.close.parentNode === line) {
      line.removeChild(st.close);
    }
  }

  // The × kept as the line's last child (added once; a second add only
  // moves it after actions say() appended).
  function keepClose(line) {
    var button = closeButton();
    if (line.lastChild !== button) {
      line.appendChild(button);
    }
  }

  function changed() {
    var line = st.line;
    if (!line) {
      return;
    }
    if (line.hidden) {
      clearTimer();
      return;
    }
    var refused = line.classList.contains("refused");
    var actions = hasActions(line);
    var text = sentence(line);
    clearTimer();
    // A refused line and one with actions keep a × first (also when they end in an ellipsis).
    if (refused || actions) {
      keepClose(line);
      return;
    }
    if (ELLIPSIS.test(text)) {
      dropClose(line);
      return;
    }
    if (!line.classList.contains("hub-range-line")) {
      dropClose(line);
      startTimer();
    }
  }

  // --- the observers -------------------------------------------------------------

  function watch(line) {
    if (st.line === line) {
      return;
    }
    if (st.watcher) {
      st.watcher.disconnect();
    }
    clearTimer();
    st.line = line;
    st.watcher = new window.MutationObserver(changed);
    st.watcher.observe(line, { childList: true, characterData: true,
      subtree: true, attributes: true, attributeFilter: ["hidden", "class"] });
    changed();
  }

  function find() {
    var line = document.getElementById("hubStatus");
    if (line && line.tagName === "P") {
      watch(line);
    }
  }

  function start() {
    if (!document.body) {
      return;
    }
    new window.MutationObserver(find).observe(document.body, { childList: true });
    find();
  }

  window.hubNotice = Object.freeze({
    seconds: seconds,
    setSeconds: setSeconds,
    apply: apply,
    armed: armed,
    hide: hide
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
}());
