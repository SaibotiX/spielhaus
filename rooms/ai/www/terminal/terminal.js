/* rooms/ai/www/terminal/terminal.js — the Terminal tab: the terminal widget
   (xterm.js with its fit add-on, vendored in /ai/xterm/) joined to the
   shell's WebSocket at /ai/term/ws. Keys go out as {"t":"in","d":...}, the
   size as {"t":"size","cols":n,"rows":n}; the shell's output comes back as
   binary frames. The terminal fills the window below the tabs, and what is
   left above an on-screen keyboard while that is open. When the connection
   drops (Caddy drops WebSockets on every reload) the page connects again
   and the server replays the last output. When the shell ends (`exit`) or
   another tab took it, Enter starts or takes it again. A web address the
   shell printed (such as Claude Code's login link) opens with a click or a
   tap. Classic script; text is set with textContent only. */
(function () {
  "use strict";

  var URL_RE = /https?:\/\/[^\s"'<>`]+/g;
  var GUTTER = 16;
  var LEAST = 160;

  var holder = document.getElementById("aiTerm");
  var stateLine = document.getElementById("aiTermState");

  function say(text) {
    if (stateLine) {
      stateLine.textContent = text;
      stateLine.hidden = !text;
    }
  }

  if (!holder || typeof window.Terminal !== "function" || !window.FitAddon) {
    say("The terminal could not be loaded; reload the page.");
    return;
  }
  var name = holder.getAttribute("data-name") || "main";
  var term = new window.Terminal({cursorBlink: true, fontSize: 14, scrollback: 5000,
                                  convertEol: false});
  var fit = new window.FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(holder);

  var socket = null;
  var waiting = false;        /* the shell ended or was taken: Enter connects again */
  var wait = 1000;

  /* The terminal's height: the rest of the window; with an on-screen
     keyboard open, all that is visible above it. */
  var placing = false;
  function place() {
    placing = false;
    var view = window.visualViewport;
    var visible = view ? view.height : window.innerHeight;
    var top = holder.getBoundingClientRect().top + window.pageYOffset;
    var keyboard = view && view.height < window.innerHeight - 120;
    var height = visible - top - GUTTER;
    if (keyboard || height < LEAST) {
      height = Math.max(LEAST, visible - GUTTER);
      document.body.style.minHeight = Math.ceil(top + visible) + "px";
      if (keyboard) {
        window.scrollTo(0, Math.max(0, top - GUTTER / 2));
      }
    } else {
      document.body.style.minHeight = "";
    }
    holder.style.height = Math.floor(height) + "px";
    try {
      fit.fit();
    } catch (error) {
      /* not laid out yet */
    }
  }
  function schedulePlace() {
    if (!placing) {
      placing = true;
      window.requestAnimationFrame(place);
    }
  }

  function send(message) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(message));
    }
  }

  function sendSize() {
    send({t: "size", cols: term.cols, rows: term.rows});
  }

  function connect() {
    var scheme = window.location.protocol === "https:" ? "wss://" : "ws://";
    var mine = new WebSocket(scheme + window.location.host + "/ai/term/ws?name=" +
                             encodeURIComponent(name));
    socket = mine;
    waiting = false;
    mine.binaryType = "arraybuffer";
    mine.addEventListener("open", function () {
      wait = 1000;
      term.reset();
      say("");
      schedulePlace();
      sendSize();
    });
    mine.addEventListener("message", function (event) {
      if (typeof event.data !== "string") {
        term.write(new Uint8Array(event.data));
        return;
      }
      var message = {};
      try {
        message = JSON.parse(event.data);
      } catch (error) {
        return;
      }
      if (message.t === "exit") {
        waiting = true;
        term.write("\r\n[The shell ended. Press Enter to start a new one.]\r\n");
      } else if (message.t === "taken") {
        waiting = true;
        term.write("\r\n[This terminal was opened in another tab or window. " +
                   "Press Enter to use it here.]\r\n");
      }
    });
    mine.addEventListener("close", function () {
      if (socket !== mine) {
        return;
      }
      socket = null;
      if (waiting) {
        return;
      }
      say("The connection dropped; connecting again…");
      schedulePlace();
      window.setTimeout(function () {
        if (socket === null && !waiting) {
          connect();
        }
      }, wait);
      wait = Math.min(10000, wait * 2);
    });
  }

  term.onData(function (data) {
    if (waiting) {
      if (data.indexOf("\r") >= 0) {
        connect();
      }
      return;
    }
    send({t: "in", d: data});
  });
  term.onResize(sendSize);

  /* Web addresses in the output are links. A line the terminal wrapped is
     read together with its other parts, so a long address stays whole. */
  term.registerLinkProvider({
    provideLinks: function (row, callback) {
      var buffer = term.buffer.active;
      var cols = term.cols;
      var first = row - 1;
      var last = row - 1;
      var line = buffer.getLine(first);
      while (first > 0 && line && line.isWrapped) {
        first -= 1;
        line = buffer.getLine(first);
      }
      line = buffer.getLine(last + 1);
      while (line && line.isWrapped) {
        last += 1;
        line = buffer.getLine(last + 1);
      }
      var text = "";
      for (var i = first; i <= last; i += 1) {
        line = buffer.getLine(i);
        var part = line ? line.translateToString(false) : "";
        while (part.length < cols) {
          part += " ";
        }
        text += part.slice(0, cols);
      }
      var links = [];
      var found;
      URL_RE.lastIndex = 0;
      while ((found = URL_RE.exec(text)) !== null) {
        var address = found[0].replace(/[.,;:!?)\]]+$/, "");
        var start = found.index;
        var end = start + address.length - 1;
        var startRow = first + Math.floor(start / cols) + 1;
        var endRow = first + Math.floor(end / cols) + 1;
        if (startRow <= row && row <= endRow) {
          links.push({
            text: address,
            range: {start: {x: start % cols + 1, y: startRow},
                    end: {x: end % cols + 1, y: endRow}},
            activate: openLink
          });
        }
      }
      callback(links.length ? links : undefined);
    }
  });

  function openLink(event, address) {
    if (/^https?:\/\//.test(address)) {
      window.open(address, "_blank", "noopener,noreferrer");
    }
  }

  window.addEventListener("resize", schedulePlace);
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", schedulePlace);
  }

  place();
  connect();
  term.focus();
}());
