// rooms/hub2/www/pemacs/pemacs-load.js — the loading line, the picture shrink and the release of the file.
// "Open It Again" only where hubViewer.address() gives one (not in the local backend).
// A file opened from an address shows "Loading 12 of 48 MB…" above 5 MB; no byte for 60 s says it stalled.
// A picture placed with the Image tool (picked, dropped, pasted) above 2,000 px on its long side is drawn at
//   2,000 px first (getFromFile of the editor manager's image manager, from `annotationeditoruimanager`).
// pagehide (not persisted) closes the viewer's document. No public API.
// Reads: hubViewer (say, address, base, range), PDFViewerApplication. No request of its own; ES2017.

(function () {
  "use strict";

  // The loading line from 5 MB on; a whole megabyte; the stall.
  var LOADING_FROM = 5242880;
  var MEGABYTE = 1048576;
  var STALL_MS = 60000;
  var STALLED = "The file stopped loading. Close the hub's other viewer "
    + "tabs, then open it again.";
  // The long side of a placed picture.
  var LONGEST = 2000;
  var JPEG_QUALITY = 0.9;
  var SHRUNK_TYPES = ["image/jpeg", "image/png"];

  var hub = window.hubViewer;
  var watching = { task: null, timer: null, said: null };
  var wrapped = new WeakSet();

  function viewer() { return window.PDFViewerApplication; }

  // --- the loading line and the stall ---------------------------------------

  // The line's words without pemacs-notice.js's "×" (its last child).
  function statusText() {
    var line = document.getElementById("hubStatus"), close, text;
    if (!line || line.hidden) {
      return null;
    }
    text = line.textContent;
    close = line.querySelector("button.hub-status-close");
    return close ? text.slice(0, text.length - close.textContent.length) : text;
  }

  // Say `text` (and the actions) and remember what the line then shows, so
  // the line is cleared later only while it still shows this script's text.
  function sayOwn(text, actions) {
    if (!hub) {
      return;
    }
    hub.say(text, undefined, actions);
    watching.said = statusText();
  }

  function stopTimer() {
    if (watching.timer !== null) {
      window.clearTimeout(watching.timer);
      watching.timer = null;
    }
  }

  // The same view again: a page view keeps its `pages=a-b`, so its
  // Save stays off.
  function againLink() {
    var link = document.createElement("a");
    var range = hub.range ? hub.range() : null;
    var address = hub.address(hub.base());
    if (!address) { return null; }
    if (range) {
      address += "&pages=" + range.first + "-" + range.last + "#page="
        + range.first + "&zoom=page-width";
    }
    link.className = "hub-action";
    link.textContent = "Open It Again";
    link.href = address;
    return link;
  }

  function startTimer(task) {
    stopTimer();
    watching.timer = window.setTimeout(function () {
      watching.timer = null;
      if (watching.task === task && hub) {
        var link = againLink();
        sayOwn(STALLED, link ? [link] : []);
      }
    }, STALL_MS);
  }

  function settled(task) {
    if (watching.task !== task) {
      return;
    }
    stopTimer();
    watching.task = null;
    if (hub && watching.said !== null && statusText() === watching.said) {
      hub.say("");
    }
    watching.said = null;
  }

  function watch(task) {
    watching.task = task;
    watching.said = null;
    var own = task.onProgress;
    task.onProgress = function (event) {
      if (typeof own === "function") {
        own.call(this, event);
      }
      if (watching.task !== task) {
        return;
      }
      var loaded = event && typeof event.loaded === "number" ? event.loaded
        : 0;
      var total = event && typeof event.total === "number" ? event.total : 0;
      if (total > 0 && loaded >= total) {
        // Every byte is here: nothing more can stall.
        stopTimer();
      } else {
        startTimer(task);
      }
      if (total > LOADING_FROM) {
        sayOwn("Loading " + Math.floor(loaded / MEGABYTE) + " of "
          + Math.floor(total / MEGABYTE) + " MB…");
      }
    };
    startTimer(task);
    task.promise.then(function () { settled(task); },
      function () { settled(task); });
  }

  document.addEventListener("webviewerloaded", function () {
    var app = viewer();
    if (!app || typeof app.open !== "function") {
      return;
    }
    var open = app.open;
    app.open = function (args) {
      var before = app.pdfLoadingTask;
      var result = open.apply(this, arguments);
      // open() awaits close() first when a task exists, so a reopen sets
      // its task later and is not watched; an open from data never is.
      var task = app.pdfLoadingTask;
      if (args && args.url && task && task !== before && task.promise) {
        watch(task);
      }
      return result;
    };
    if (app.initializedPromise) {
      app.initializedPromise.then(listenForEditors);
    }
  });

  // --- the picture shrink ---------------------------------------------------

  function shrink(file) {
    if (!file || SHRUNK_TYPES.indexOf(file.type) < 0
        || typeof window.createImageBitmap !== "function") {
      return Promise.resolve(file);
    }
    var bitmap = null;
    return window.createImageBitmap(file).then(function (made) {
      bitmap = made;
      var long = Math.max(bitmap.width, bitmap.height);
      if (long <= LONGEST) {
        return file;
      }
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * LONGEST / long);
      canvas.height = Math.round(bitmap.height * LONGEST / long);
      var context = canvas.getContext("2d");
      if (!context) {
        return file;
      }
      context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      return new Promise(function (resolve) {
        canvas.toBlob(function (blob) {
          resolve(blob ? new File([blob], file.name, { type: file.type })
            : file);
        }, file.type, file.type === "image/jpeg" ? JPEG_QUALITY : undefined);
      });
    }).catch(function () {
      return file;
    }).then(function (result) {
      if (bitmap && typeof bitmap.close === "function") {
        bitmap.close();
      }
      return result;
    });
  }

  function wrapManager(uiManager) {
    if (!uiManager || wrapped.has(uiManager)) {
      return;
    }
    var images = uiManager.imageManager;
    if (!images || typeof images.getFromFile !== "function") {
      return;
    }
    wrapped.add(uiManager);
    var getFromFile = images.getFromFile;
    images.getFromFile = function (file) {
      var manager = this;
      return shrink(file).then(function (result) {
        return getFromFile.call(manager, result);
      });
    };
  }

  function listenForEditors() {
    var app = viewer();
    if (!app || !app.eventBus) {
      return;
    }
    app.eventBus.on("annotationeditoruimanager", function (event) {
      wrapManager(event ? event.uiManager : null);
    });
  }

  // --- the release when the page is left --------------------------------------

  window.addEventListener("pagehide", function (event) {
    if (event.persisted) {
      return;
    }
    var app = viewer();
    if (!app || typeof app.close !== "function") {
      return;
    }
    // The hub's beforeunload already warned about unsaved notes; without
    // the flag, close() frees the file instead of starting the viewer's
    // own download of the notes while the page goes.
    delete app._annotationStorageModified;
    app.close();
  });
}());
