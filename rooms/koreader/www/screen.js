/* rooms/koreader/www/screen.js — the reader's page, first half: KOReader's
   screen on a canvas, joined to the room by the WebSocket at /koreader/ws
   (app/reader/viewer.py has the messages). The second half, input.js, sends
   touches, keys and text and runs the room's buttons; it uses what this
   file leaves in window.krRoom.

   The room sends the parts of KOReader's screen that changed as pictures;
   each is drawn where it belongs and answered, and only then the next one
   comes. The canvas has exactly the screen's pixels, and the page asks
   KOReader for a screen of exactly the pixels it has room for (one upright
   page, or the whole window), so text is drawn sharp, never scaled. When
   another page has asked for another size, the screen is shown scaled to
   fit. A screen KOReader has turned (landscape) is shown turned upright.
   While there is no screen (KOReader starts, was closed, is missing) one
   line says so. A tab nobody looks at for ten minutes lets go of the room,
   so that KOReader can be closed there, and comes back when it is seen.

   Classic script; text is set with textContent only. */
(function () {
  "use strict";

  var HIDDEN_PAUSE = 10 * 60 * 1000;   /* a tab nobody looks at lets go after this */

  var stage = document.getElementById("krStage");
  var canvas = document.getElementById("krScreen");
  var note = document.getElementById("krNote");
  var sayLine = document.getElementById("krSay");
  var startButton = document.getElementById("krStart");
  var about = document.getElementById("krAbout");
  if (!stage || !canvas || !canvas.getContext || !window.WebSocket) {
    if (sayLine) {
      sayLine.textContent = "This browser cannot show KOReader's screen.";
    }
    return;
  }
  var ctx = canvas.getContext("2d", {alpha: false});

  var socket = null;
  var wait = 1000;
  var everOpen = false;
  var paused = false;               /* the tab was hidden for long: connect again when it is seen */
  var hiddenTimer = null;
  var rotation = 0;                 /* how KOReader has turned its screen (0 to 3) */
  var painted = false;              /* a picture of the running KOReader is on the canvas */
  var state = {state: "", exit: null, by: "", version: ""};
  var chain = Promise.resolve();    /* pictures are drawn one after the other */
  var asked = "";                   /* the size asked for last */
  var askTimer = null;

  function stored(name, fallback) {
    try {
      var value = window.localStorage.getItem(name);
      return value === null ? fallback : value;
    } catch (error) {
      return fallback;
    }
  }
  function store(name, value) {
    try {
      window.localStorage.setItem(name, value);
    } catch (error) {
      /* private mode: the choice lasts as long as the page */
    }
  }
  var mode = stored("krMode", "page");                       /* "page" or "window" */

  function send(message) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(message));
    }
  }

  /* ---------- what is said while there is no screen ---------- */

  function say(text, offerStart) {
    sayLine.textContent = text;
    startButton.hidden = !offerStart;
    note.hidden = !text;
  }

  function showState() {
    var running = state.state === "running";
    if (!running) {
      painted = false;
    }
    canvas.hidden = !(running && painted);
    if (running) {
      say(painted ? "" : "KOReader is starting…", false);
    } else if (state.state === "starting") {
      say("KOReader is starting…", false);
    } else if (state.state === "stopping") {
      say("KOReader is closing…", false);
    } else if (state.state === "missing") {
      say("KOReader has not been handed in to this room yet. Hand it in with " +
          "rooms/koreader/tools/handin.sh on your workstation, then run bin/spielhaus up koreader.", false);
    } else if (state.state === "stopped") {
      if (state.by === "idle") {
        say("KOReader was closed because nobody was looking. Your place in the book is kept.", true);
      } else if (state.by === "bridge") {
        say("KOReader started, but the room's patch inside it did not answer. " +
            "Its last lines (in the menu) may say why.", true);
      } else if (state.exit !== null && state.exit !== 0 && state.by === "itself") {
        say("KOReader ended by itself (code " + state.exit + "). Its last lines (in the menu) may say why.", true);
      } else {
        say("KOReader is closed.", true);
      }
    }
    showAbout();
  }

  function showAbout() {
    about.textContent = (state.version ? "KOReader " + state.version : "KOReader") +
      (painted ? " · screen " + canvas.width + " × " + canvas.height : "");
  }

  /* ---------- the canvas: its place and its size ---------- */

  function turned() {
    return rotation === 1 || rotation === 3;
  }

  /* The pixels the page has room for, as the screen is seen: the whole
     window, or one page (3 wide and 4 high; 4 wide and 3 high when KOReader
     has turned its screen on its side). A window narrower than that page,
     a phone's, is used whole. */
  function room() {
    var ratio = window.devicePixelRatio || 1;
    var width = stage.clientWidth;
    var height = stage.clientHeight;
    var shape = turned() ? 4 / 3 : 3 / 4;
    if (mode === "page" && width > height * shape) {
      width = Math.round(height * shape);
    }
    return [Math.max(1, Math.round(width * ratio)), Math.max(1, Math.round(height * ratio))];
  }

  function place() {
    var ratio = window.devicePixelRatio || 1;
    var seenWidth = (turned() ? canvas.height : canvas.width) / ratio;
    var seenHeight = (turned() ? canvas.width : canvas.height) / ratio;
    var scale = Math.min(1, (stage.clientWidth + 0.5) / seenWidth, (stage.clientHeight + 0.5) / seenHeight);
    canvas.style.width = (canvas.width / ratio * scale) + "px";
    canvas.style.height = (canvas.height / ratio * scale) + "px";
    canvas.style.transform = "translate(-50%, -50%) rotate(" + (-90 * rotation) + "deg)";
  }

  function askSize() {
    askTimer = null;
    if (state.state !== "running") {
      return;
    }
    var size = room();
    if (turned()) {
      size = [size[1], size[0]];
    }
    var text = size[0] + "x" + size[1];
    if (text !== asked) {
      asked = text;
      send(["s", size[0], size[1]]);
    }
  }
  function askSizeSoon() {
    if (askTimer !== null) {
      window.clearTimeout(askTimer);
    }
    askTimer = window.setTimeout(askSize, 250);
  }

  /* ---------- pictures ---------- */

  function decode(blob) {
    if (window.createImageBitmap) {
      return window.createImageBitmap(blob);
    }
    return new Promise(function (resolve, reject) {
      var address = URL.createObjectURL(blob);
      var image = new Image();
      image.onload = function () {
        URL.revokeObjectURL(address);
        resolve(image);
      };
      image.onerror = function () {
        URL.revokeObjectURL(address);
        reject(new Error("picture"));
      };
      image.src = address;
    });
  }

  function paint(part, image) {
    if (canvas.width !== part.width || canvas.height !== part.height || rotation !== part.rotation) {
      if (canvas.width !== part.width) {
        canvas.width = part.width;
      }
      if (canvas.height !== part.height) {
        canvas.height = part.height;
      }
      var turnedBefore = turned();
      rotation = part.rotation;
      place();
      showAbout();
      if (turned() !== turnedBefore) {
        askSizeSoon();              /* a page on its side has another shape */
      }
    }
    ctx.drawImage(image, part.x, part.y);
    if (image.close) {
      image.close();
    }
    if (!painted) {
      painted = true;
      place();
      showState();
    }
  }

  function takePicture(buffer, from) {
    if (buffer.byteLength < 18) {
      return;
    }
    var view = new DataView(buffer);
    if (view.getUint8(0) !== 1) {
      return;
    }
    var part = {
      rotation: view.getUint8(1) & 3,
      x: view.getUint16(2, true), y: view.getUint16(4, true),
      width: view.getUint16(10, true), height: view.getUint16(12, true),
      count: view.getUint32(14, true)
    };
    var blob = new Blob([new Uint8Array(buffer, 18)], {type: "image/png"});
    chain = chain.then(function () {
      return decode(blob);
    }).then(function (image) {
      if (socket === from) {
        paint(part, image);
      }
    }).catch(function () {
      /* a picture that could not be read: the next whole one repairs it */
    }).then(function () {
      if (socket === from) {
        send(["a", part.count]);
      }
    });
  }

  /* ---------- the connection ---------- */

  function connect() {
    var scheme = window.location.protocol === "https:" ? "wss://" : "ws://";
    var mine = new WebSocket(scheme + window.location.host + "/koreader/ws");
    socket = mine;
    paused = false;
    mine.binaryType = "arraybuffer";
    mine.addEventListener("open", function () {
      wait = 1000;
      everOpen = true;
      asked = "";
      painted = false;
      if (window.krRoom.onOpen) {
        window.krRoom.onOpen();
      }
    });
    mine.addEventListener("message", function (event) {
      if (socket !== mine) {
        return;
      }
      if (typeof event.data !== "string") {
        takePicture(event.data, mine);
        return;
      }
      var message = null;
      try {
        message = JSON.parse(event.data);
      } catch (error) {
        return;
      }
      if (message && message.t === "state") {
        var before = state.state;
        state = message;
        showState();
        if (state.state === "running" && before !== "running") {
          askSize();
        }
      }
    });
    mine.addEventListener("close", function () {
      if (socket !== mine) {
        return;
      }
      socket = null;
      painted = false;
      canvas.hidden = true;
      if (paused) {
        say("Paused while this tab was not looked at.", false);
        return;
      }
      say("The connection dropped; connecting again…", false);
      if (!everOpen) {
        /* never let in: the login may have run out */
        window.fetch("/koreader/api/status", {credentials: "same-origin"}).then(function (answer) {
          if (answer.status === 401) {
            window.location.href = "/koreader/login";
          }
        }).catch(function () {
          /* the room is not there: keep trying */
        });
      }
      window.setTimeout(function () {
        if (socket === null && !paused) {
          connect();
        }
      }, wait);
      wait = Math.min(10000, wait * 2);
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      hiddenTimer = window.setTimeout(function () {
        paused = true;
        if (socket) {
          socket.close();
        }
      }, HIDDEN_PAUSE);
    } else {
      if (hiddenTimer !== null) {
        window.clearTimeout(hiddenTimer);
        hiddenTimer = null;
      }
      if (paused && socket === null) {
        connect();
      }
    }
  });

  window.addEventListener("resize", function () {
    place();
    askSizeSoon();
  });

  /* What input.js needs. */
  window.krRoom = {
    canvas: canvas,
    send: send,
    place: place,
    askSize: askSize,
    askSizeSoon: askSizeSoon,
    stored: stored,
    store: store,
    rotation: function () {
      return rotation;
    },
    mode: function () {
      return mode;
    },
    setMode: function (value) {
      mode = value;
      store("krMode", value);
      askSize();
    }
  };

  place();
  connect();
}());
