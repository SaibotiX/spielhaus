// rooms/hub2/www/files/upload.js — the file browser's uploads, loaded with
// <script src> only. Without it the forms still work: the browser's
// "Add files" form posts multipart/form-data to /hub/files/upload.
// With it:
// - A form with data-upload and data-folder (the browser's "Add files")
//   sends each chosen file as its own raw request (the file as the body,
//   Content-Type application/octet-stream) to /hub/documents, with name,
//   folder and, for files of a chosen folder, path (the file's relative
//   folders) in the query string. The "A whole folder" picker is shown
//   where the browser supports it.
// - A form with data-upload and data-version (a file page's "Upload a new
//   version") sends the file to its action with origin=upload and the
//   version the page showed as `base`.
// - Files dropped from the desktop onto a list with data-dropzone (folders
//   too, read through the entries API) go the same way into that folder.
// A file above the form's data-limit is refused before it is sent. One
// line per file says what happened. A 409 (a file of that name is in the
// folder) shows "New version", "Keep both" and "Skip"; a version saved on
// a stale base shows the hub's sentence and "Make version N current".
// When every file is stored or skipped the page loads again. Text reaches
// the page only through textContent.
"use strict";

(function () {
  var REFUSALS = {
    400: "Not stored: the request was refused.",
    401: "Please log in again.",
    403: "Refused: open the page again and retry.",
    404: "The file no longer exists.",
    408: "The upload took too long and was stopped.",
    413: "Larger than the largest upload.",
    415: "This kind of file is not stored. Put it into a zip to keep it anyway."
  };

  function words() {
    return (window.hub && window.hub.words) || {};
  }

  function clear(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  function say(line, text, refused) {
    clear(line);
    line.appendChild(document.createTextNode(text));
    line.className = refused ? "refused" : "";
  }

  function button(text, type) {
    var element = document.createElement("button");
    element.type = type || "button";
    element.textContent = text;
    return element;
  }

  function query(pairs) {
    return pairs.filter(function (pair) {
      return pair[1] !== "" && pair[1] !== undefined && pair[1] !== null;
    }).map(function (pair) {
      return encodeURIComponent(pair[0]) + "=" + encodeURIComponent(String(pair[1]));
    }).join("&");
  }

  function post(address, file) {
    return fetch(address, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream", "Accept": "application/json" },
      body: file
    }).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (answer) {
        return { ok: response.ok, status: response.status, answer: answer };
      });
    }, function () {
      return { ok: false, status: 0, answer: {} };
    });
  }

  function refusal(reply) {
    if (reply.status === 0) {
      return words().noAnswer || "The hub could not be reached.";
    }
    if (reply.status === 401 || reply.status === 413) {
      return REFUSALS[reply.status];
    }
    return reply.answer.sentence || REFUSALS[reply.status] || words().refused || "Refused.";
  }

  // A stale base: the sentence and "Make version N current".
  function stale(line, name, answer) {
    var number = Number(answer.make_current);
    say(line, name + ": " + String(answer.sentence || ""));
    var form = document.createElement("form");
    form.method = "post";
    form.action = "/hub/documents/" + Number(answer.id) + "/versions/" + number + "/restore";
    form.appendChild(button("Make version " + number + " current", "submit"));
    line.appendChild(form);
    return "held";
  }

  function settle(line, name, reply) {
    if (reply.ok && reply.answer.stale) {
      return stale(line, name, reply.answer);
    }
    if (reply.ok) {
      say(line, name + ": " + (reply.answer.unchanged ? String(reply.answer.sentence) : "stored."));
      return "stored";
    }
    say(line, name + ": " + refusal(reply), true);
    return "refused";
  }

  // A 409: resolves once the user has chosen.
  function conflict(line, file, address, answer) {
    return new Promise(function (resolve) {
      var choices = document.createElement("span");
      var asVersion = button("New version");
      var keepBoth = button("Keep both");
      var skip = button("Skip");
      say(line, file.name + ": " + String(answer.sentence || ""));
      choices.className = "choices";
      [asVersion, keepBoth, skip].forEach(function (element) {
        choices.appendChild(element);
      });
      line.appendChild(choices);
      function sending(target) {
        say(line, file.name + ": uploading…");
        post(target, file).then(function (reply) {
          resolve(settle(line, file.name, reply));
        });
      }
      asVersion.addEventListener("click", function () {
        sending("/hub/documents/" + Number(answer.id) + "/versions?" +
          query([["name", file.name], ["origin", "upload"], ["base", Number(answer.version)]]));
      });
      keepBoth.addEventListener("click", function () {
        sending(address + "&collision=both");
      });
      skip.addEventListener("click", function () {
        say(line, file.name + ": skipped.");
        resolve("skipped");
      });
    });
  }

  // One file; resolves to "stored", "refused", "held" or, for a 409, to
  // {later: a promise of the user's choice}.
  function send(job, list, limit) {
    var file = job.file;
    var line = document.createElement("li");
    list.appendChild(line);
    if (limit && file.size > limit) {
      say(line, file.name + ": " + REFUSALS[413], true);
      return Promise.resolve("refused");
    }
    say(line, file.name + ": uploading…");
    return post(job.address, file).then(function (reply) {
      if (reply.status === 409 && reply.answer.error === "conflict") {
        return { later: conflict(line, file, job.address, reply.answer) };
      }
      return settle(line, file.name, reply);
    });
  }

  // Send the jobs one after another, then reload when all are settled.
  function run(jobs, list, limit, submit) {
    clear(list);
    if (!jobs.length) {
      say(list.appendChild(document.createElement("li")), "Choose a file first.", true);
      return;
    }
    if (submit) {
      submit.disabled = true;
    }
    var outcomes = [];
    jobs.reduce(function (chain, job) {
      return chain.then(function () {
        return send(job, list, limit).then(function (outcome) {
          outcomes.push(outcome && outcome.later ? outcome.later : outcome);
        });
      });
    }, Promise.resolve()).then(function () {
      if (submit) {
        submit.disabled = false;
      }
      return Promise.all(outcomes);
    }).then(function (done) {
      var stored = done.filter(function (o) { return o === "stored"; }).length;
      var settled = done.filter(function (o) { return o === "stored" || o === "skipped"; }).length;
      if (settled === jobs.length && stored > 0) {
        window.location.reload();
      } else if (stored > 0) {
        say(list.appendChild(document.createElement("li")),
          stored + " of " + jobs.length + " stored; load the page again to see them.");
      }
    });
  }

  function folderJob(folder, file, path) {
    var pairs = [["name", file.name], ["folder", folder]];
    if (path) {
      pairs.push(["path", path]);
    }
    return { file: file, address: "/hub/documents?" + query(pairs) };
  }

  function relativeFolder(file) {
    var place = String(file.webkitRelativePath || "");
    var cut = place.lastIndexOf("/");
    return cut > 0 ? place.slice(0, cut) : "";
  }

  function jobsOf(form) {
    var jobs = [];
    var picked = form.querySelector("[data-files-input]");
    var whole = form.querySelector("[data-folder-input]");
    var files = picked && picked.files ? Array.prototype.slice.call(picked.files) : [];
    if (form.hasAttribute("data-version")) {
      return files.slice(0, 1).map(function (file) {
        return { file: file, address: form.getAttribute("action") + "?" +
          query([["name", file.name], ["origin", "upload"], ["base", form.getAttribute("data-version")]]) };
      });
    }
    var folder = form.getAttribute("data-folder") || "";
    files.forEach(function (file) { jobs.push(folderJob(folder, file, "")); });
    if (whole && whole.files) {
      Array.prototype.forEach.call(whole.files, function (file) {
        jobs.push(folderJob(folder, file, relativeFolder(file)));
      });
    }
    return jobs;
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.hasAttribute || !form.hasAttribute("data-upload")) {
      return;
    }
    event.preventDefault();
    var list = form.querySelector("[data-upload-list]");
    if (list) {
      run(jobsOf(form), list, Number(form.getAttribute("data-limit")) || 0,
        form.querySelector('button[type="submit"]'));
    }
  });

  // --- the folder picker and the files dropped from the desktop ----------

  function readEntry(entry, path, found) {
    if (entry.isFile) {
      return new Promise(function (resolve) {
        entry.file(function (file) {
          found.push({ file: file, path: path });
          resolve();
        }, function () { resolve(); });
      });
    }
    if (!entry.isDirectory) {
      return Promise.resolve();
    }
    var inner = path ? path + "/" + entry.name : entry.name;
    var reader = entry.createReader();
    return new Promise(function (resolve) {
      var all = [];
      function more() {
        reader.readEntries(function (batch) {
          if (!batch.length) {
            Promise.all(all.map(function (child) {
              return readEntry(child, inner, found);
            })).then(resolve);
            return;
          }
          all = all.concat(Array.prototype.slice.call(batch));
          more();
        }, function () { resolve(); });
      }
      more();
    });
  }

  function dropped(transfer) {
    var items = transfer.items ? Array.prototype.slice.call(transfer.items) : [];
    var entries = items.map(function (item) {
      return item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
    }).filter(function (entry) { return entry; });
    if (!entries.length) {
      return Promise.resolve(Array.prototype.slice.call(transfer.files || []).map(function (file) {
        return { file: file, path: "" };
      }));
    }
    var found = [];
    return Promise.all(entries.map(function (entry) {
      return readEntry(entry, "", found);
    })).then(function () { return found; });
  }

  function hasFiles(event) {
    var types = event.dataTransfer ? Array.prototype.slice.call(event.dataTransfer.types || []) : [];
    return types.indexOf("Files") >= 0;
  }

  function setUp() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-folder-input]"), function (input) {
      if ("webkitdirectory" in input) {
        input.closest("label").hidden = false;
      }
    });
    var zone = document.querySelector("ul[data-dropzone]");
    var form = document.querySelector("form[data-upload][data-folder]");
    if (!zone || !form) {
      return;
    }
    zone.addEventListener("dragover", function (event) {
      if (hasFiles(event)) {
        event.preventDefault();
        zone.classList.add("drop-active");
      }
    });
    zone.addEventListener("dragleave", function (event) {
      if (event.target === zone) {
        zone.classList.remove("drop-active");
      }
    });
    zone.addEventListener("drop", function (event) {
      if (!hasFiles(event)) {
        return;
      }
      event.preventDefault();
      zone.classList.remove("drop-active");
      var folder = zone.getAttribute("data-folder") || "";
      var details = form.closest("details");
      if (details) {
        details.open = true;
      }
      dropped(event.dataTransfer).then(function (found) {
        run(found.map(function (one) { return folderJob(folder, one.file, one.path); }),
          form.querySelector("[data-upload-list]"), Number(form.getAttribute("data-limit")) || 0, null);
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setUp);
  } else {
    setUp();
  }
})();
