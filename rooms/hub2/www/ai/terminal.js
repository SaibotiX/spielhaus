// rooms/hub2/www/ai/terminal.js — the AI terminal of /hub/ai and of
// /hub/ai/frame (the PDF viewer's AI window), loaded with <script src>
// only and only on those two pages, after the vendored widget
// (www/xterm/xterm.js and addon-fit.js). The terminal stands alone: no
// buttons and no fields around it.
// - The mount #aiTerm names the session: data-kind "hub" (session "hub")
//   or "pdf" with data-doc (session "pdf-<doc>"). On load the session is
//   started (POST /hub/api/ai/sessions; a live one is kept as it is), then
//   its WebSocket joined at /hub/ai/term/ws?name=<name>. Keys go out as
//   {"t":"in","d":...}, the size as {"t":"size","cols","rows"}; Claude's
//   output comes back as binary frames, the end as {"t":"exit"}, another
//   window taking the session as {"t":"taken"}.
// - When the session ended, was taken by another window or could not be
//   started, the terminal or the line says so and Enter starts or takes
//   it again.
// - A dropped connection is joined again with a growing pause (Caddy
//   drops WebSockets on every reload; the AI room replays the last
//   output), after asking GET /hub/api/ai/status whether the session
//   still lives.
// - A web address the terminal printed (Claude's login link) opens with a
//   click or a tap.
// - On /hub/ai the terminal fills the window below the tabs, and what is
//   left above an on-screen keyboard while that is open; in the frame the
//   stylesheet lets it fill the iframe.
// - The line #aiTermState shows only while it has something to say; a
//   lost login says "Log in again.". Text reaches the page only through
//   textContent.
"use strict";

(function () {
  var URL_RE = /https?:\/\/[^\s"'<>`]+/g;
  var GUTTER = 16;
  var LEAST = 160;
  var LOGIN = "Log in again.";
  var AGAIN = " Press Enter to try again.";
  var SAY = {
    too_many: "Four AI sessions are running: end one in the AI room's Settings first.",
    no_link: "The AI room cannot be reached.",
    no_claude: "Claude Code is not installed yet: open the AI room's Settings.",
    unknown_doc: "This PDF is not in the hub (any more).",
    not_pdf: "This file is not a PDF."
  };

  var holder = document.getElementById("aiTerm");
  if (!holder) {
    return;
  }
  var line = document.getElementById("aiTermState");

  function say(text) {
    if (line) {
      line.textContent = text;
      line.hidden = !text;
    }
    schedulePlace();
  }

  var kind = holder.getAttribute("data-kind") === "pdf" ? "pdf" : "hub";
  var doc = holder.getAttribute("data-doc") || "";
  var name = kind === "pdf" ? "pdf-" + doc : "hub";
  var term = null;
  var fit = null;
  var socket = null;
  var finished = true;      // no session joined (yet, or any more): Enter starts
  var starting = false;
  var wait = 1000;
  var timer = null;
  var placing = false;

  // The terminal's height on /hub/ai: the rest of the window; with the
  // on-screen keyboard open, all that is visible under the sticky menu. The
  // frame's height is the stylesheet's.
  function place() {
    placing = false;
    if (!term) {
      return;
    }
    if (kind === "hub") {
      var view = window.visualViewport;
      var visible = view ? view.height : window.innerHeight;
      var top = holder.getBoundingClientRect().top + window.pageYOffset;
      var menu = document.querySelector("header.top");
      var above = menu ? menu.getBoundingClientRect().height : 0;
      var keyboard = !!view && view.height < window.innerHeight - 120;
      var height = visible - top - GUTTER;
      if (keyboard || height < LEAST) {
        height = Math.max(LEAST, visible - above - GUTTER);
        document.body.style.minHeight = Math.ceil(top + visible) + "px";
        if (keyboard) {
          window.scrollTo(0, Math.max(0, top - above - GUTTER / 2));
        }
      } else {
        document.body.style.minHeight = "";
      }
      holder.style.height = Math.floor(height) + "px";
    }
    try {
      fit.fit();
    } catch (error) {
      // A hidden or zero-sized mount has no size yet.
    }
  }

  function schedulePlace() {
    if (!placing) {
      placing = true;
      window.requestAnimationFrame(place);
    }
  }

  if (typeof window.Terminal !== "function" || !window.FitAddon) {
    say("The terminal could not be loaded; reload the page.");
    return;
  }
  term = new window.Terminal({ cursorBlink: true, fontSize: 14, scrollback: 5000,
                               convertEol: false });
  fit = new window.FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(holder);

  // {status, answer}: the parsed JSON or {}; a failed fetch is status 0,
  // a redirect (the login page) is status 401.
  function request(path, body) {
    var init = { credentials: "same-origin", cache: "no-store", redirect: "manual",
                 headers: { "Accept": "application/json" } };
    if (body !== undefined) {
      init.method = "POST";
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    return window.fetch(path, init).then(function (response) {
      if (response.type === "opaqueredirect") {
        return { status: 401, answer: {} };
      }
      return response.json().catch(function () {
        return {};
      }).then(function (answer) {
        return { status: response.status, answer: answer || {} };
      });
    }, function () {
      return { status: 0, answer: {} };
    });
  }

  function refusal(reply) {
    if (reply.status === 401) {
      return LOGIN;
    }
    if (reply.status === 0) {
      return "The hub could not be reached; check the connection.";
    }
    var code = reply.answer.error;
    if (typeof code === "string" && SAY[code]) {
      return SAY[code];
    }
    if (typeof reply.answer.sentence === "string" && reply.answer.sentence) {
      return reply.answer.sentence;
    }
    return "The hub refused this.";
  }

  // The session is not joined: say why (on the line, or in the terminal
  // under what it last showed); Enter starts or takes it again.
  function ended(text, inTerminal) {
    finished = true;
    window.clearTimeout(timer);
    if (inTerminal) {
      say("");
      term.write("\r\n[" + text + "]\r\n");
    } else {
      say(text);
    }
  }

  function start() {
    if (starting) {
      return;
    }
    starting = true;
    window.clearTimeout(timer);
    finished = false;
    say("Starting Claude…");
    var body = kind === "pdf" ? { kind: "pdf", doc: Number(doc) } : { kind: "hub" };
    request("/hub/api/ai/sessions", body).then(function (reply) {
      starting = false;
      if (reply.status >= 200 && reply.status < 300 && reply.answer.ok) {
        if (typeof reply.answer.name === "string" && reply.answer.name) {
          name = reply.answer.name;
        }
        wait = 1000;
        connect();
        return;
      }
      ended(reply.status === 401 ? LOGIN : refusal(reply) + AGAIN, false);
    });
  }

  function connect() {
    if (socket) {
      return;
    }
    var scheme = window.location.protocol === "https:" ? "wss://" : "ws://";
    var opened = false;
    var here = new WebSocket(scheme + window.location.host + "/hub/ai/term/ws?name=" +
                             encodeURIComponent(name));
    socket = here;
    here.binaryType = "arraybuffer";
    here.addEventListener("open", function () {
      opened = true;
      wait = 1000;
      term.reset();
      say("");
      sendSize();
    });
    here.addEventListener("message", function (event) {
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
        ended("Claude ended. Press Enter to start again.", true);
      } else if (message.t === "taken") {
        ended("This session was opened in another tab or window. Press Enter to use it here.",
              true);
      }
    });
    here.addEventListener("close", function () {
      if (socket !== here) {
        return;           // an old connection, already let go
      }
      socket = null;
      if (finished) {
        return;
      }
      say(opened ? "The connection dropped; connecting again…" : "Connecting again…");
      later();
    });
  }

  // After a pause: does the session still live? Then join it again.
  function later() {
    window.clearTimeout(timer);
    timer = window.setTimeout(check, wait);
    wait = Math.min(10000, wait * 2);
  }

  function check() {
    if (finished || socket) {
      return;
    }
    request("/hub/api/ai/status").then(function (reply) {
      if (finished || socket) {
        return;
      }
      if (reply.status === 401) {
        ended(LOGIN, false);
        return;
      }
      var answer = reply.answer;
      if (reply.status !== 200 || !answer.link) {
        say(reply.status === 200 ? SAY.no_link : refusal(reply));
        later();
        return;
      }
      var alive = (answer.sessions || []).some(function (session) {
        return session && session.name === name && session.alive;
      });
      if (alive) {
        connect();
      } else {
        ended("The session ended. Press Enter to start again.", true);
      }
    });
  }

  function send(message) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(message));
    }
  }

  function sendSize() {
    send({ t: "size", cols: term.cols, rows: term.rows });
  }

  term.onData(function (data) {
    if (finished) {
      if (data.indexOf("\r") >= 0) {
        var old = socket;
        socket = null;
        if (old) {
          old.close();
        }
        start();
      }
      return;
    }
    send({ t: "in", d: data });
  });
  term.onResize(sendSize);

  // Web addresses in the output are links. A line the terminal wrapped is
  // read together with its other parts, so a long address stays whole.
  term.registerLinkProvider({
    provideLinks: function (row, callback) {
      var buffer = term.buffer.active;
      var cols = term.cols;
      var first = row - 1;
      var last = row - 1;
      var part = buffer.getLine(first);
      while (first > 0 && part && part.isWrapped) {
        first -= 1;
        part = buffer.getLine(first);
      }
      part = buffer.getLine(last + 1);
      while (part && part.isWrapped) {
        last += 1;
        part = buffer.getLine(last + 1);
      }
      var text = "";
      for (var i = first; i <= last; i += 1) {
        part = buffer.getLine(i);
        var words = part ? part.translateToString(false) : "";
        while (words.length < cols) {
          words += " ";
        }
        text += words.slice(0, cols);
      }
      var links = [];
      var found;
      URL_RE.lastIndex = 0;
      while ((found = URL_RE.exec(text)) !== null) {
        var address = found[0].replace(/[.,;:!?)\]]+$/, "");
        var from = found.index;
        var to = from + address.length - 1;
        var fromRow = first + Math.floor(from / cols) + 1;
        var toRow = first + Math.floor(to / cols) + 1;
        if (fromRow <= row && row <= toRow) {
          links.push({
            text: address,
            range: { start: { x: from % cols + 1, y: fromRow },
                     end: { x: to % cols + 1, y: toRow } },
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
  if (typeof window.ResizeObserver === "function") {
    new window.ResizeObserver(schedulePlace).observe(holder);
  }
  // A mobile browser puts the page to sleep: join again at once when it is back.
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && !finished && !socket && !starting) {
      wait = 1000;
      check();
    }
  });

  place();
  start();
  term.focus();
}());
