// rooms/hub2/www/pemacs/pemacs-viewer.js — the bridge into the vendored PDF.js viewer: options, Back, Save, the status line.
// The address, Save, restore and Back go through pemacsStore; the local backend opens files.
// The page's query is pemacsStore.address(): a refused or framed one is taken out before the viewer reads it.
// webviewerloaded: preferences, scripting and XML-based PDF forms off, the whole file at once, English, touch toolbar, the page
//   organiser off, comments on; an attached PDF downloads. Back (#hubBack) goes to store.backUrl(), hidden when null.
//   Save (#hubSave) sends pdfDocument.saveDocument() through store.pdf.save (hub: a new version; local: a download).
//   hub: a dropped PDF and the viewer's own file pickers do nothing. local: the viewer's file input and drop open a
//   file; its name and size go to store.setLocalFile at `fileinputchange` (at `documentloaded` when none came).
// window.hubViewer (frozen): id(), key(), base(), setBase(n), back(), unsaved(), say(text, kind, actions),
//   reason(status, body), address(version, page) (null in the local backend), setPending(flag), maxBytes, range(),
//   save() -> Promise<bool>, app(), bus(), markChanged(), hasFile().
// html[data-pemacs-backend] carries the backend for the stylesheets. One beforeunload guard (unsaved or pending).
// textContent and createElement only; ES2017, no optional chaining.

(function () {
  "use strict";

  var store = window.pemacsStore;
  var LOCAL = store.backend() === "local";
  var VIEW_ONLY = "Open the whole document to add notes.";
  var where = store.address();
  var state = { busy: false, unsaved: false, pending: false, refused: where.refused, framed: where.framed,
    range: where.range, back: where.back };
  var REASONS = {
    404: "this file is no longer in the hub.",
    413: "the file with your notes is larger than 64 MB.",
    415: "the hub does not take this kind of file."
  };
  var SAVE_LOGIN = "log in to the hub again in another tab, then save again.";
  var statusLine = null, saveButton = null;

  document.documentElement.setAttribute("data-pemacs-backend", store.backend());
  if (state.refused || state.framed) {
    window.history.replaceState(null, "", window.location.pathname);
  }

  function app() { return window.PDFViewerApplication || null; }
  function bus() { var a = app(); return a && a.eventBus ? a.eventBus : null; }

  document.addEventListener("webviewerloaded", function () {
    var options = window.PDFViewerApplicationOptions, a = app();
    if (!options) { return; }
    options.setAll({
      disablePreferences: true,
      enableScripting: false,
      enableXfa: false,
      disableRange: true,
      disableStream: true,
      defaultUrl: "",
      localeProperties: { lang: "en-US" },
      toolbarDensity: 2,
      enableMerge: false,
      enableSplitMerge: false,
      enableComment: true,
      enableHighlightFloatingButton: true
    });
    if (!a || !a.initializedPromise) { return; }
    a.initializedPromise.then(function () {
      var manager = a.downloadManager, b = bus();
      if (manager) {
        manager._getOpenDataUrl = function () { throw new Error("attached files are downloaded"); };
      }
      if (!LOCAL || !b) { return; }
      b.on("fileinputchange", function (event) {
        var input = event ? event.fileInput : null, picked = input && input.files ? input.files[0] : null;
        if (picked) { store.setLocalFile(picked.name, picked.size); }
      });
      b.on("documentloaded", function () {
        if (store.document().key || !a.pdfDocument) { return; }
        a.pdfDocument.getDownloadInfo().then(function (info) {
          if (!store.document().key) { store.setLocalFile(store.document().title, info && info.length ? info.length : 0); }
        }, function () { return null; });
      });
    });
  });

  // --- the status line ----------------------------------------------------------------------------------------

  function say(text, kind, actions) {
    if (!statusLine) {
      statusLine = document.createElement("p");
      statusLine.id = "hubStatus";
      statusLine.className = "hub-status";
      statusLine.setAttribute("role", "status");
      statusLine.title = "Tap to hide";
      statusLine.addEventListener("click", function (event) {
        if (!event.target.closest("a, button")) { statusLine.hidden = true; }
      });
      document.body.appendChild(statusLine);
    }
    statusLine.textContent = text;
    (actions || []).forEach(function (element) {
      statusLine.appendChild(document.createTextNode(" "));
      statusLine.appendChild(element);
    });
    statusLine.classList.toggle("refused", kind === "refused");
    statusLine.classList.remove("hub-range-line");
    statusLine.hidden = !text;
  }

  // The viewer on this document: `version` pinned (none: the hub pins the current one), `page` as the hash.
  function viewerAddress(version, page) {
    var id = store.document().id;
    return id === null ? null : store.viewerUrl(id, { version: version, page: page, back: state.back });
  }

  function makeCurrentButton(number) {
    var button = document.createElement("button");
    button.type = "button";
    button.id = "hubMakeCurrent";
    button.className = "hub-action";
    button.textContent = "Make Version " + number + " Current";
    button.addEventListener("click", function () {
      button.disabled = true;
      store.pdf.restore(number).then(function () {
        window.location.assign(viewerAddress(null, null));
      }, function () {
        button.disabled = false;
        say("Not done: version " + number + " is not current.", "refused", [button]);
      });
    });
    return button;
  }

  // --- saving -------------------------------------------------------------------------------------------------

  function reason(status, body) {
    if (body && typeof body.sentence === "string" && body.sentence) { return body.sentence; }
    if (REASONS[status]) { return REASONS[status]; }
    if (status === 0 || status === 401) { return SAVE_LOGIN; }
    return "the hub refused this; reload the page and try again.";
  }

  function finishEditing(a) {
    try {
      var manager = a.pdfViewer._layerProperties.annotationEditorUIManager;
      if (manager) { manager.endCurrentEditing(); }
    } catch (ignored) {
      // A viewer without this: what is stored is saved.
    }
  }

  function setBusy(flag) {
    state.busy = flag;
    if (saveButton) { saveButton.disabled = flag; }
  }

  async function save() {
    var a = app(), data, answer;
    if (state.range) { say(VIEW_ONLY, "refused"); return false; }
    if (state.busy || (!LOCAL && store.document().id === null)) { return false; }
    if (!a || !a.pdfDocument) { say("Not saved: no file is open.", "refused"); return false; }
    finishEditing(a);
    if (!a._annotationStorageModified && !state.unsaved) {
      say("Nothing new to save.");
      return false;
    }
    setBusy(true);
    say("Saving…");
    try {
      try {
        data = await a.pdfDocument.saveDocument();
      } catch (error) {
        state.unsaved = true;
        say("Not saved: the viewer could not write the file.", "refused");
        return false;
      }
      if (data.byteLength > store.pdf.MAX_BYTES) {
        state.unsaved = true;
        say("Not saved: the file is larger than 64 MB.", "refused");
        return false;
      }
      try {
        answer = await store.pdf.save(data);
      } catch (error) {
        state.unsaved = true;
        var e = error || {};
        say("Not saved: " + (e.sentence && e.sentence !== "" && e.status !== 401 && e.status !== 0
          ? e.sentence : reason(typeof e.status === "number" ? e.status : 0, null)), "refused");
        return false;
      }
      state.unsaved = false;
      if (LOCAL) { say("Downloaded."); return true; }
      if (answer.stale && answer.makeCurrent !== null) {
        say(answer.sentence || "Another device saved first; both are kept.", "refused",
          [makeCurrentButton(answer.makeCurrent)]);
      } else {
        say(answer.sentence || (answer.version !== null ? "Saved as version " + answer.version + "." : "Saved."));
      }
      return true;
    } finally {
      setBusy(false);
    }
  }

  // --- the toolbar --------------------------------------------------------------------------------------------

  function addControls() {
    var right = document.getElementById("toolbarViewerRight"), left = document.getElementById("toolbarViewerLeft");
    var back = store.backUrl();
    if (state.framed) { say("Not opened: the viewer works only as a page of its own.", "refused"); return; }
    if (state.refused) { say("Not opened: this address names no file.", "refused"); }
    if (left) {
      var link = document.createElement("a");
      link.className = "hub-back";
      link.id = "hubBack";
      link.textContent = "Back";
      if (back) { link.href = back; } else { link.hidden = true; }
      left.insertBefore(link, left.firstChild);
    }
    if (!right || state.range || (!LOCAL && store.document().id === null)) { return; }
    saveButton = document.createElement("button");
    saveButton.type = "button";
    saveButton.id = "hubSave";
    saveButton.className = "hub-save";
    saveButton.title = LOCAL ? "Download the file with your notes" : "Save your notes as a new version";
    saveButton.textContent = "Save";
    saveButton.addEventListener("click", function () { save(); });
    right.insertBefore(saveButton, document.getElementById("secondaryToolbarToggle"));
  }

  // --- keeping other files out (hub) --------------------------------------------------------------------------

  function refuseDrop(event) {
    var items = event.dataTransfer ? event.dataTransfer.items : null;
    if (items && Array.prototype.some.call(items, function (item) { return item.type === "application/pdf"; })) {
      event.preventDefault();
      event.stopPropagation();
    }
  }

  if (!LOCAL) {
    window.addEventListener("dragover", refuseDrop, true);
    window.addEventListener("drop", refuseDrop, true);
    window.addEventListener("change", function (event) {
      var target = event.target;
      if (target && (target.id === "fileInput" || target.id === "viewsManagerAddFilePicker")) {
        event.stopPropagation();
        target.value = "";
      }
    }, true);
  }

  window.hubViewer = Object.freeze({
    id: function () { return store.document().id; },
    key: function () { return store.document().key; },
    base: function () { return store.document().version; },
    setBase: function (number) { store.setVersion(number); },
    back: function () { return state.back; },
    unsaved: function () {
      var a = app();
      if (a && a.pdfDocument) { finishEditing(a); }
      return (!!a && a._annotationStorageModified === true) || state.unsaved;
    },
    say: say,
    reason: reason,
    address: viewerAddress,
    setPending: function (flag) { state.pending = !!flag; },
    maxBytes: store.pdf.MAX_BYTES,
    range: function () { return state.range ? { first: state.range.first, last: state.range.last } : null; },
    save: save,
    app: app,
    bus: bus,
    markChanged: function () { state.unsaved = true; },
    hasFile: function () { var a = app(); return !!a && !!a.pdfDocument; }
  });

  window.addEventListener("beforeunload", function (event) {
    if (state.unsaved || state.pending) {
      event.preventDefault();
      event.returnValue = "";
    }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", addControls);
  } else {
    addControls();
  }
}());
