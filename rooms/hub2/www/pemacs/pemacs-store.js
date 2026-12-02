// rooms/hub2/www/pemacs/pemacs-store.js — the bundle's one door to the outside: every address, fetch and storage.
// Backends: "hub" (the page lives under /hub/: the hub's routes with the cookie) and "local" (any other origin:
//   the file state in IndexedDB "pemacs" / store "files", settings and layouts in localStorage, Save a download).
// window.pemacsStore (frozen):
//   backend() · document() -> {id, key, version, title} · setLocalFile(name, size) · setVersion(n)
//   address() -> {refused, framed, range: {first, last} | null, back} (the page's own query, read once at load)
//   fileUrl(id, version) · viewerUrl(id, {page, version, back: string | true}) · backUrl()
//   terminalUrl() -> the AI window's page /hub/ai/frame?doc=<id> (null in the local backend or without a file)
//   state.load() -> {rev, state} · state.save(state) -> {rev} | rejects {code: "conflict", rev, state} | {code: "refused", sentence}
//   state.rev() (the revision last loaded or saved) · state.remote() -> {rev, version} (hub: GET …/pemacs/rev, the store's
//     rev untouched; local: the store's rev and null) | rejects {code: "refused", sentence}
//   settings.get() / settings.save(object)
//   layout.panels.get() / save(object | null) · layout.split.get() / save(object | null[, documentId])
//   shortcuts() · siblings(all) -> [{id, title, ext, size, folder}] · file(id, {signal, onHeaders, onProgress}) -> {data, version, size}
//   pdf.save(bytes) -> {version, stale, sentence, makeCurrent} · pdf.restore(n) -> version · pdf.insertBlank(after, count) · pdf.MAX_BYTES
// Reads: location, window.pemacsDefaults (local shortcuts, at DOMContentLoaded), PDFViewerApplication (the open
//   file's bytes for insertBlank, its file name for the title).
// Fetches: credentials same-origin, cache no-store, redirect manual; status 0 or 401 counts as the login lost.
// No markup, no listener but one DOMContentLoaded; ES2017, no optional chaining.

(function () {
  "use strict";

  var FILE = /^\/hub\/documents\/([0-9]{1,12})\/file(?:\?v=([0-9]{1,6}))?$/;
  var PAGES = /^([1-9][0-9]{0,5})-([1-9][0-9]{0,5})$/;
  var BACK = /^\/hub\/[A-Za-z0-9\/_.~?=&%-]*$/;
  var VIEWER = "/hub/pdfjs/web/viewer.html";
  var MAX_BYTES = 64000000;
  var SETTINGS = { open: "one", outlines: false, beside: false, keyboard_with_edit: false, frame_tabs: true };
  var LOGIN = "Log in to the hub again in another tab.";
  var KEYS = { settings: "pemacs.settings", panels: "pemacs.layout", split: "pemacs.split." };
  var BACKEND = window.location.pathname.indexOf("/hub/") === 0 ? "hub" : "local";
  var doc = { id: null, key: "", version: null, name: "", size: 0 };
  var rev = null;
  var cache = { shortcuts: null, settings: null, db: null };

  function copy(value) { return value === undefined ? undefined : JSON.parse(JSON.stringify(value)); }
  function isObject(value) { return !!value && typeof value === "object" && !Array.isArray(value); }
  function refusal(code, sentence) { return { code: code, sentence: sentence }; }

  // --- the page's own address ---------------------------------------------------------------------------------
  function framed() { try { return window.top !== window; } catch (error) { return true; } }
  function safeBack(text) {
    if (typeof text !== "string" || text.length > 500 || !BACK.test(text)) { return null; }
    var lower = text.toLowerCase(), parts = text.split("?")[0].split("/"), j;
    if (["//", "://", "%2e", "%2f", "%5c", "%00"].some(function (bad) { return lower.indexOf(bad) !== -1; })) { return null; }
    for (j = 0; j < parts.length; j += 1) { if (parts[j] === "." || parts[j] === "..") { return null; } }
    return text;
  }
  // One `file` (any letter case), at most one `pages` and `back`; anything else and nothing opens.
  function parse() {
    var params = new URLSearchParams(window.location.search), files = [], backs = [], ranges = [], others = false;
    var out = { refused: false, framed: framed(), range: null, back: null };
    params.forEach(function (value, key) {
      if (key.toLowerCase() === "file") { files.push(value); } else if (key === "back") { backs.push(value); }
      else if (key === "pages") { ranges.push(value); } else { others = true; }
    });
    out.back = backs.length === 1 ? safeBack(backs[0]) : null;
    if (out.framed || (files.length === 0 && !others && ranges.length === 0)) { return out; }
    var cut = ranges.length === 1 ? PAGES.exec(ranges[0]) : null;
    var found = BACKEND === "hub" && files.length === 1 && !others && ranges.length < 2 && backs.length < 2
      && (ranges.length === 0 || (cut && Number(cut[1]) <= Number(cut[2]))) ? FILE.exec(files[0]) : null;
    if (!found) { out.refused = true; out.back = null; return out; }
    doc.id = Number(found[1]);
    doc.version = found[2] ? Number(found[2]) : null;
    out.range = cut ? { first: Number(cut[1]), last: Number(cut[2]) } : null;
    return out;
  }
  var ADDRESS = parse();

  function address() { return copy(ADDRESS); }
  function app() { return window.PDFViewerApplication || null; }
  function title() {
    if (BACKEND === "local" && doc.name) { return doc.name; }
    var a = app(), name = "";
    try { name = a ? String(a._docFilename || "") : ""; } catch (error) { name = ""; }
    name = decodeURIComponent(name.replace(/%(?![0-9A-Fa-f]{2})/g, "%25")).replace(/[\\\/:*?"<>|\u0000-\u001f]/g, "_");
    return name || "document.pdf";
  }
  function documentInfo() { return { id: doc.id, key: BACKEND === "hub" ? (doc.id === null ? "" : String(doc.id)) : doc.key,
    version: doc.version, title: title() }; }
  function setLocalFile(name, size) {
    if (BACKEND !== "local") { return; }
    var named = String(name || "document.pdf").slice(0, 200), key = named + "|" + (Number(size) || 0);
    if (key !== doc.key) { rev = null; }
    doc.name = named; doc.size = Number(size) || 0; doc.key = key;
  }
  function setVersion(n) { doc.version = typeof n === "number" && isFinite(n) ? n : null; }
  function fileUrl(id, version) {
    return "/hub/documents/" + Number(id) + "/file" + (version ? "?v=" + Number(version) : "");
  }
  // back: a path, or true for the open file's own viewer address in the plain form safe_back keeps.
  function viewerUrl(id, options) {
    var o = options || {}, back = o.back === true && doc.id !== null ? VIEWER + "?file=" + fileUrl(doc.id) : safeBack(o.back);
    if (BACKEND !== "hub" || id === null || id === undefined) { return null; }
    return VIEWER + "?file=" + encodeURIComponent(fileUrl(id, o.version)) + (back ? "&back=" + encodeURIComponent(back) : "")
      + (o.page ? "#page=" + Number(o.page) : "");
  }
  function terminalUrl() { return BACKEND === "hub" && doc.id !== null ? "/hub/ai/frame?doc=" + Number(doc.id) : null; }
  function backUrl() {
    if (BACKEND !== "hub") { return null; }
    return ADDRESS.back !== null ? ADDRESS.back : doc.id === null ? "/hub/files" : "/hub/documents/" + doc.id;
  }

  // --- requests -----------------------------------------------------------------------------------------------
  // {status, body}: body is the parsed JSON or null; a rejected fetch is status 0.
  function request(url, init) {
    return window.fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store", redirect: "manual" }, init || {}))
      .then(function (reply) {
        return reply.text().then(function (text) {
          var body = null;
          try { body = JSON.parse(text); } catch (error) { body = null; }
          return { status: reply.status, body: isObject(body) ? body : null };
        }, function () { return { status: reply.status, body: null }; });
      }, function () { return { status: 0, body: null }; });
  }
  function json(url, value, extra) {
    return request(url, Object.assign({ method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(value) }, extra || {}));
  }
  function form(url, pairs) {
    return request(url, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(pairs).toString() });
  }
  function good(reply) { return reply.status >= 200 && reply.status < 300 && !!reply.body; }
  // The rejection of a failed hub reply: the server's sentence, the login line, or a plain refusal.
  function failure(reply, fallback) {
    if (reply.status === 0 || reply.status === 401) { return refusal("refused", LOGIN); }
    var said = reply.body && typeof reply.body.sentence === "string" ? reply.body.sentence : "";
    return refusal("refused", said || fallback);
  }
  function needsHub() { return Promise.reject(refusal("refused", "Needs the hub.")); }
  function docBase() { return "/hub/documents/" + doc.id; }

  // --- local storage ------------------------------------------------------------------------------------------
  function readLocal(key, fallback) {
    try { var text = window.localStorage.getItem(key); return text === null ? fallback : JSON.parse(text); } catch (error) { return fallback; }
  }
  function writeLocal(key, value) {
    try {
      if (value === null) { window.localStorage.removeItem(key); } else { window.localStorage.setItem(key, JSON.stringify(value)); }
      return Promise.resolve(true);
    } catch (error) { return Promise.reject(refusal("refused", "Not saved: this browser keeps nothing here.")); }
  }
  function openDb() {
    if (cache.db) { return cache.db; }
    cache.db = new Promise(function (resolve, reject) {
      var asked;
      try { asked = window.indexedDB.open("pemacs", 1); } catch (error) { reject(error); return; }
      asked.onupgradeneeded = function () { if (!asked.result.objectStoreNames.contains("files")) { asked.result.createObjectStore("files"); } };
      asked.onsuccess = function () { resolve(asked.result); };
      asked.onerror = function () { reject(asked.error); };
    });
    cache.db.catch(function () { cache.db = null; });
    return cache.db;
  }
  // work(objectStore, done) inside one transaction; resolves what done() was given.
  function withFiles(mode, work) {
    return openDb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction("files", mode), out;
        tx.oncomplete = function () { resolve(out); };
        tx.onerror = tx.onabort = function () { reject(tx.error); };
        work(tx.objectStore("files"), function (value) { out = value; });
      });
    });
  }

  // --- the file state -----------------------------------------------------------------------------------------
  function loadState() {
    if (BACKEND === "hub") {
      if (doc.id === null) { return Promise.reject(refusal("refused", "No file.")); }
      return request(docBase() + "/pemacs.json").then(function (reply) {
        if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "The boxes did not load."); }
        rev = Number(reply.body.rev) || 0;
        return { rev: rev, state: reply.body.state || null };
      });
    }
    var key = doc.key;
    if (!key) { return Promise.resolve({ rev: 0, state: null }); }
    return withFiles("readonly", function (files, done) {
      var got = files.get(key);
      got.onsuccess = function () { done(got.result || null); };
    }).then(function (record) {
      if (key !== doc.key) { throw refusal("refused", "Another file opened."); }
      rev = record ? Number(record.rev) || 0 : 0;
      return { rev: rev, state: record ? copy(record.state) : null };
    }, function () { throw refusal("refused", "This browser keeps no boxes here."); });
  }
  // The server's revision and the document's current version, for pemacs-boxsync.js; the store's rev stays as it is.
  function remoteRev() {
    if (BACKEND !== "hub") { return Promise.resolve({ rev: rev === null ? 0 : rev, version: null }); }
    if (doc.id === null) { return Promise.reject(refusal("refused", "No file.")); }
    return request(docBase() + "/pemacs/rev").then(function (reply) {
      if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "The boxes did not load."); }
      var v = Number(reply.body.version);
      return { rev: Number(reply.body.rev) || 0, version: v >= 1 ? v : null };
    });
  }
  function saveState(state, options) {   // options.keepalive: a save at page close (fetch keepalive, small bodies)
    var sent = rev === null ? 0 : rev, body = { rev: sent, state: state };
    if (BACKEND === "hub") {
      if (doc.id === null) { return Promise.reject(refusal("refused", "Not saved: no file.")); }
      return json(docBase() + "/pemacs", body, options && options.keepalive && JSON.stringify(body).length < 60000
        ? { keepalive: true } : null).then(function (reply) {
        var b = reply.body;
        if (reply.status === 409 && b && b.code === "conflict") {
          rev = Number(b.rev) || 0;
          throw { code: "conflict", rev: rev, state: b.state || null };
        }
        if (!good(reply) || b.ok !== true) { throw failure(reply, "Not saved."); }
        rev = Number(b.rev) || sent + 1;
        return { rev: rev };
      });
    }
    var key = doc.key, conflict = null;
    if (!key) { return Promise.reject(refusal("refused", "Not saved: no file.")); }
    return withFiles("readwrite", function (files, done) {
      var got = files.get(key);
      got.onsuccess = function () {
        var record = got.result, now = record ? Number(record.rev) || 0 : 0;
        if (now !== sent) { conflict = { code: "conflict", rev: now, state: record ? record.state : null }; done(null); return; }
        files.put({ rev: now + 1, state: copy(state) }, key);
        done(now + 1);
      };
    }).then(function (made) {
      if (conflict) { if (key === doc.key) { rev = conflict.rev; } throw conflict; }
      if (key === doc.key) { rev = made; }
      return { rev: made };
    }, function (error) {
      if (error && error.code === "conflict") { throw error; }
      throw refusal("refused", "Not saved: this browser keeps no boxes here.");
    });
  }

  // --- settings, layouts --------------------------------------------------------------------------------------
  function withDefaults(given) {
    var out = copy(SETTINGS);
    if (isObject(given)) { Object.keys(SETTINGS).forEach(function (k) { if (given[k] !== undefined) { out[k] = given[k]; } }); }
    return out;
  }
  function getSettings() {
    if (cache.settings) { return cache.settings.then(copy); }
    cache.settings = BACKEND === "local" ? Promise.resolve(withDefaults(readLocal(KEYS.settings, null)))
      : request("/hub/pemacs/settings.json").then(function (reply) {   // a non-good reply rejects; the cache is dropped
        if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "The settings did not load."); }
        return withDefaults(reply.body.settings);
      });
    cache.settings.catch(function () { cache.settings = null; });
    return cache.settings.then(copy);
  }
  function saveSettings(object) {
    var value = withDefaults(object);
    var done = BACKEND === "local" ? writeLocal(KEYS.settings, value).then(function () { return value; })
      : json("/hub/pemacs/settings", value).then(function (reply) {
        if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "Not saved."); }
        return withDefaults(reply.body.settings);
      });
    return done.then(function (saved) { cache.settings = Promise.resolve(saved); return copy(saved); });
  }
  function getPanels() {
    if (BACKEND === "local") { var kept = readLocal(KEYS.panels, null); return Promise.resolve(isObject(kept) ? kept : null); }
    return shortcuts().then(function (answer) { return answer && isObject(answer.layout) ? answer.layout : null; },
      function () { return null; });
  }
  function savePanels(value) {
    var kept = isObject(value) ? value : null;
    if (BACKEND === "local") { return writeLocal(KEYS.panels, kept); }
    return postLayout("/hub/settings/viewer", kept);
  }
  // `layout=<JSON>`, or `layout=` alone to forget the kept value.
  function postLayout(url, kept) {
    return form(url, [["layout", kept ? JSON.stringify(kept) : ""]]).then(function (reply) {
      if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "Not saved."); }
      return true;
    });
  }
  function getSplit() {
    if (BACKEND === "local") {
      var kept = doc.key ? readLocal(KEYS.split + doc.key, null) : null;
      return Promise.resolve(isObject(kept) ? kept : null);
    }
    if (doc.id === null) { return Promise.resolve(null); }
    return request(docBase() + "/layout.json").then(function (reply) {
      return good(reply) && reply.body.ok === true && isObject(reply.body.layout) ? reply.body.layout : null;
    });
  }
  function saveSplit(value, documentId) {
    var kept = isObject(value) ? value : null, id = documentId === undefined || documentId === null ? doc.id : Number(documentId);
    if (BACKEND === "local") { return doc.key ? writeLocal(KEYS.split + doc.key, kept) : needsHub(); }
    if (id === null) { return Promise.reject(refusal("refused", "No file.")); }
    return postLayout("/hub/documents/" + id + "/layout", kept);
  }

  // --- shortcuts, siblings, a file's bytes --------------------------------------------------------------------
  function domReady() {
    return new Promise(function (resolve) { if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", resolve); } else { resolve(); } });
  }
  function shortcuts() {
    if (cache.shortcuts) { return cache.shortcuts; }
    cache.shortcuts = BACKEND === "local" ? domReady().then(function () {
      var given = window.pemacsDefaults && isObject(window.pemacsDefaults.shortcuts) ? copy(window.pemacsDefaults.shortcuts) : null;
      var kept = readLocal(KEYS.panels, null);
      if (!given) { throw new Error("no defaults"); }
      given.layout = isObject(kept) ? kept : null;
      return given;
    }) : request("/hub/shortcuts.json" + (doc.id === null ? "" : "?document=" + doc.id)).then(function (reply) {
      if (!good(reply)) { throw new Error("status " + reply.status); }
      return reply.body;
    });
    return cache.shortcuts;
  }
  function siblings(all) {
    if (BACKEND !== "hub" || doc.id === null) { return Promise.resolve([]); }
    return request(docBase() + "/siblings" + (all ? "?all=1" : "")).then(function (reply) {
      var list = good(reply) && Array.isArray(reply.body.documents) ? reply.body.documents : [];
      return list.filter(isObject).map(function (d) {
        return { id: Number(d.id), title: String(d.title || ""), ext: String(d.ext || ""), size: Number(d.size) || 0, folder: String(d.folder || "") };
      });
    });
  }
  // A PDF of the hub read through a reader: Error("gone") on 404, Error("signin") on another type (the login page).
  function file(id, options) {
    var o = options || {};
    return window.fetch(fileUrl(id), { credentials: "same-origin", cache: "no-store", signal: o.signal }).then(function (reply) {
      if (reply.status === 404) { throw new Error("gone"); }
      if (!reply.ok) { throw new Error("status " + reply.status); }
      var type = String(reply.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase(), path = "";
      try { path = new URL(reply.url).pathname; } catch (error) { path = ""; }
      if (path === "/hub/login" || type !== "application/pdf") { throw new Error("signin"); }
      var version = Number(reply.headers.get("X-Hub-Version")), total = Number(reply.headers.get("Content-Length")) || 0;
      var reader = reply.body.getReader(), chunks = [], loaded = 0;
      if (typeof o.onHeaders === "function") { o.onHeaders(version > 0 ? version : null, total); }
      function pump() {
        return reader.read().then(function (step) {
          if (step.done) {
            var out = new Uint8Array(loaded), at = 0;
            chunks.forEach(function (chunk) { out.set(chunk, at); at += chunk.length; });
            return { data: out, version: version > 0 ? version : null, size: total || loaded };
          }
          chunks.push(step.value);
          loaded += step.value.length;
          if (typeof o.onProgress === "function") { o.onProgress(loaded, total); }
          return pump();
        });
      }
      return pump();
    });
  }

  // --- the PDF: save, restore, blank pages ------------------------------------------------------------------
  function download(bytes) {
    var url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
    var link = document.body.appendChild(Object.assign(document.createElement("a"), { href: url, download: title() }));
    link.click();
    link.remove();
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    return Promise.resolve({ version: null, stale: false, sentence: "", makeCurrent: null });
  }
  function postVersion(query, bytes) {
    if (doc.id === null) { return Promise.reject(refusal("refused", "No file.")); }
    if (bytes.byteLength > MAX_BYTES) { return Promise.reject(refusal("refused", "The file is larger than 64 MB.")); }
    return request(docBase() + "/versions?" + new URLSearchParams(query).toString(), { method: "POST",
      headers: { "Content-Type": "application/pdf" }, body: new Blob([bytes], { type: "application/pdf" })
    }).then(function (reply) {
      var b = reply.body;
      if (!good(reply)) { throw Object.assign(failure(reply, ""), { status: reply.status }); }
      var version = typeof b.version === "number" ? b.version : null;
      return { version: version, stale: !!b.stale, sentence: typeof b.sentence === "string" ? b.sentence : "",
        makeCurrent: typeof b.make_current === "number" ? b.make_current : null };
    });
  }
  function savePdf(bytes) {
    if (BACKEND === "local") { return download(bytes); }
    var query = [["origin", "viewer"]];
    if (doc.version !== null) { query.push(["base", String(doc.version)]); }
    return postVersion(query, bytes).then(function (answer) {
      if (answer.version !== null) { doc.version = answer.version; }
      return answer;
    });
  }
  function restore(number) {
    if (BACKEND !== "hub" || doc.id === null) { return needsHub(); }
    return request(docBase() + "/versions/" + Number(number) + "/restore", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json" }, body: "" }).then(function (reply) {
      if (!good(reply) || reply.body.ok !== true) { throw failure(reply, "Not done."); } return typeof reply.body.version === "number" ? reply.body.version : true;
    });
  }
  // One white 210 x 297 picture per page, each bitmap made anew (the extractor transfers it).
  function blank() {
    var canvas = Object.assign(document.createElement("canvas"), { width: 210, height: 297 }), context = canvas.getContext("2d");
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, 210, 297);
    return window.createImageBitmap(canvas);
  }
  async function insertBlank(after, count) {
    var a = app(), entries = [{ document: null }], i;
    if (BACKEND !== "hub") { return needsHub(); }
    if (!a || !a.pdfDocument) { throw refusal("refused", "The file is not open yet."); }
    for (i = 0; i < count; i += 1) { entries.push({ image: await blank(), insertAfter: Number(after) - 1 }); }
    var bytes = await a.pdfDocument.extractPages(entries);
    var query = [["origin", "pages"]];
    if (doc.version !== null) { query.push(["base", String(doc.version)]); }
    query.push(["after", String(after)], ["inserted", String(count)], ["what", "blank"], ["name", "pages.pdf"]);
    return postVersion(query, bytes);
  }

  window.pemacsStore = Object.freeze({
    backend: function () { return BACKEND; }, document: documentInfo, setLocalFile: setLocalFile, setVersion: setVersion,
    address: address, fileUrl: fileUrl, viewerUrl: viewerUrl, backUrl: backUrl, terminalUrl: terminalUrl,
    state: Object.freeze({ load: loadState, save: saveState, rev: function () { return rev; }, remote: remoteRev }),
    settings: Object.freeze({ get: getSettings, save: saveSettings, DEFAULTS: Object.freeze(copy(SETTINGS)) }),
    layout: Object.freeze({ panels: Object.freeze({ get: getPanels, save: savePanels }),
      split: Object.freeze({ get: getSplit, save: saveSplit }) }),
    shortcuts: shortcuts, siblings: siblings, file: file,
    pdf: Object.freeze({ save: savePdf, restore: restore, insertBlank: insertBlank, MAX_BYTES: MAX_BYTES })
  });
}());
