/* rooms/koreader/www/input.js — the reader's page, second half: what goes
   to KOReader, and the room's own buttons. It uses what screen.js left in
   window.krRoom (the canvas, send(), the screen's turn and size).

   A finger, a pen or the mouse on the canvas goes to KOReader as a touch
   (up to five at once, so two fingers can pinch), the wheel as the wheel,
   keys as keys, and what is typed (also through an input method, as for
   Japanese) as text: the unseen text area holds the keyboard's focus for
   that. Keys pressed together with Ctrl or the command key stay the
   browser's. The two large buttons are the page buttons, the keys a reading
   device has at its side, which the Yomu plugin reads with: on a keyboard
   they are Page Down and Page Up. The bar they sit in can be hidden (a
   small button in the corner brings it back); it is shown at first on a
   device that is touched, hidden on one with a keyboard.

   Classic script; text is set with textContent only. */
(function () {
  "use strict";

  var room = window.krRoom;
  if (!room) {
    return;                         /* screen.js said why */
  }
  var PAGE_BACK = 1073741899;       /* SDL's PageUp: KOReader's "RPgBack" */
  var PAGE_FORWARD = 1073741902;    /* SDL's PageDown: KOReader's "RPgFwd" */
  var KEYS = {
    Backspace: 8, Tab: 9, Enter: 13, Escape: 27, Delete: 127,
    ArrowUp: 1073741906, ArrowDown: 1073741905, ArrowLeft: 1073741904, ArrowRight: 1073741903,
    PageUp: PAGE_BACK, PageDown: PAGE_FORWARD, Home: 1073741898, End: 1073741901,
    Insert: 1073741897, F1: 1073741882, F6: 1073741887, F7: 1073741888,
    Shift: 1073742049, Alt: 1073742050, ContextMenu: 1073741925
  };
  var SLOTS = 5;

  var canvas = room.canvas;
  var send = room.send;
  var keys = document.getElementById("krKeys");
  var bar = document.getElementById("krBar");
  var handle = document.getElementById("krHandle");
  var menu = document.getElementById("krMenu");
  var menuButton = document.getElementById("krMenuButton");
  var fitItem = document.getElementById("krFit");
  var startButton = document.getElementById("krStart");
  var touchDevice = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  var barShown = room.stored("krBar", touchDevice ? "1" : "0") === "1";

  /* How the page is used: by touch (KOReader then shows its own keyboard
     on the screen) or with a keyboard and a mouse. It is told at the start
     and whenever it changes. */
  var used = "";
  function useBy(kind) {
    if (kind !== used) {
      used = kind;
      send(["i", kind]);
    }
  }
  room.onOpen = function () {
    used = "";
    useBy(touchDevice ? "touch" : "keys");
  };

  /* ---------- touches ---------- */

  var contacts = {};                /* pointer id -> slot */
  var moves = {};                   /* slot -> the newest move not sent yet */
  var moving = false;

  /* Where on KOReader's screen (in its memory's pixels) a pointer is. */
  function point(event) {
    var box = canvas.getBoundingClientRect();
    var dx = event.clientX - (box.left + box.width / 2);
    var dy = event.clientY - (box.top + box.height / 2);
    var angle = -90 * room.rotation() * Math.PI / 180;
    var lx = dx * Math.cos(angle) + dy * Math.sin(angle);
    var ly = -dx * Math.sin(angle) + dy * Math.cos(angle);
    var x = (lx / canvas.offsetWidth + 0.5) * canvas.width;
    var y = (ly / canvas.offsetHeight + 0.5) * canvas.height;
    return [Math.max(0, Math.min(canvas.width - 1, Math.round(x))),
            Math.max(0, Math.min(canvas.height - 1, Math.round(y)))];
  }

  function flushMoves() {
    moving = false;
    for (var slot in moves) {
      if (Object.prototype.hasOwnProperty.call(moves, slot)) {
        var move = moves[slot];
        send(["m", Number(slot), move[0], move[1], move[2]]);
      }
    }
    moves = {};
  }

  canvas.addEventListener("pointerdown", function (event) {
    if (event.pointerType === "mouse" && event.button !== 0) {
      return;
    }
    event.preventDefault();
    closeMenu();
    keys.focus({preventScroll: true});
    useBy(event.pointerType === "mouse" ? "keys" : "touch");
    var taken = {};
    var id;
    for (id in contacts) {
      if (Object.prototype.hasOwnProperty.call(contacts, id)) {
        taken[contacts[id]] = true;
      }
    }
    var slot = 0;
    while (taken[slot]) {
      slot += 1;
    }
    if (slot >= SLOTS) {
      return;
    }
    contacts[event.pointerId] = slot;
    try {
      canvas.setPointerCapture(event.pointerId);
    } catch (error) {
      /* the pointer is gone already */
    }
    var at = point(event);
    send(["d", slot, at[0], at[1], Math.round(event.timeStamp)]);
  });

  canvas.addEventListener("pointermove", function (event) {
    var slot = contacts[event.pointerId];
    if (slot === undefined) {
      return;
    }
    event.preventDefault();
    var at = point(event);
    moves[slot] = [at[0], at[1], Math.round(event.timeStamp)];
    if (!moving) {
      moving = true;
      window.requestAnimationFrame(flushMoves);
    }
  });

  function lift(event) {
    var slot = contacts[event.pointerId];
    if (slot === undefined) {
      return;
    }
    event.preventDefault();
    delete contacts[event.pointerId];
    if (moves[slot]) {
      flushMoves();
    }
    var at = point(event);
    send(["u", slot, at[0], at[1], Math.round(event.timeStamp)]);
  }
  canvas.addEventListener("pointerup", lift);
  canvas.addEventListener("pointercancel", lift);
  canvas.addEventListener("contextmenu", function (event) {
    event.preventDefault();
  });

  var wheelRest = 0;
  canvas.addEventListener("wheel", function (event) {
    event.preventDefault();
    var unit = event.deltaMode === 1 ? 33 : (event.deltaMode === 2 ? 300 : 1);
    wheelRest += event.deltaY * unit;
    var notches = wheelRest > 0 ? Math.floor(wheelRest / 100) : Math.ceil(wheelRest / 100);
    if (notches) {
      wheelRest -= notches * 100;
      send(["w", 0, -Math.max(-3, Math.min(3, notches))]);
    }
  }, {passive: false});

  /* ---------- keys and text ---------- */

  function keyCode(event) {
    if (Object.prototype.hasOwnProperty.call(KEYS, event.key)) {
      return KEYS[event.key];
    }
    if (event.key && event.key.length === 1) {
      var code = event.key.toLowerCase().charCodeAt(0);
      if (code >= 32 && code <= 126) {
        return code;
      }
    }
    return null;
  }

  function onKey(down) {
    return function (event) {
      if (event.isComposing || event.keyCode === 229 || event.ctrlKey || event.metaKey) {
        return;                     /* an input method at work, or the browser's own shortcut */
      }
      var target = event.target;
      if (target !== keys && target !== document.body && target !== canvas) {
        return;                     /* a button of the room has the focus: Enter and Space are its own */
      }
      var code = keyCode(event);
      if (code === null) {
        return;
      }
      if (down && event.key === "Escape" && !menu.hidden) {
        closeMenu();
        return;
      }
      /* a printable key keeps its effect in the text area: what it types
         goes to KOReader as text; every other key is KOReader's alone */
      if (event.key.length !== 1 || target !== keys) {
        event.preventDefault();
      }
      if (down) {
        useBy("keys");
      }
      send(["k", down, code]);
    };
  }
  window.addEventListener("keydown", onKey(1));
  window.addEventListener("keyup", onKey(0));

  function sendTyped() {
    var text = keys.value;
    keys.value = "";
    if (text) {
      send(["t", text]);
    }
  }
  keys.addEventListener("input", function (event) {
    if (!event.isComposing) {
      sendTyped();
    }
  });
  keys.addEventListener("compositionend", sendTyped);

  function press(code) {
    send(["k", 1, code]);
    send(["k", 0, code]);
    keys.focus({preventScroll: true});
  }
  document.getElementById("krBack").addEventListener("click", function () {
    press(PAGE_BACK);
  });
  document.getElementById("krForward").addEventListener("click", function () {
    press(PAGE_FORWARD);
  });

  /* ---------- the room's buttons ---------- */

  function showBar() {
    bar.hidden = !barShown;
    handle.hidden = barShown;
    room.place();
    room.askSizeSoon();
  }
  function closeMenu() {
    menu.hidden = true;
    menuButton.setAttribute("aria-expanded", "false");
  }
  function showMode() {
    fitItem.textContent = room.mode() === "page" ? "Use the whole window" : "Show one upright page";
  }
  menuButton.addEventListener("click", function () {
    menu.hidden = !menu.hidden;
    menuButton.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
  });
  handle.addEventListener("click", function () {
    barShown = true;
    room.store("krBar", "1");
    showBar();
  });
  document.getElementById("krHide").addEventListener("click", function () {
    barShown = false;
    room.store("krBar", "0");
    closeMenu();
    showBar();
  });
  fitItem.addEventListener("click", function () {
    room.setMode(room.mode() === "page" ? "window" : "page");
    showMode();
    closeMenu();
  });
  document.getElementById("krFull").addEventListener("click", function () {
    closeMenu();
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else if (document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(function () {
        /* not allowed here (some mobile browsers): nothing happens */
      });
    }
  });
  document.getElementById("krRestart").addEventListener("click", function () {
    closeMenu();
    send(["do", "restart"]);
  });
  document.getElementById("krStop").addEventListener("click", function () {
    closeMenu();
    send(["do", "stop"]);
  });
  startButton.addEventListener("click", function () {
    send(["do", "start"]);
  });

  showMode();
  showBar();
  keys.focus({preventScroll: true});
}());
