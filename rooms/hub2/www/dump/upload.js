// rooms/hub2/www/dump/upload.js — sending a pile to the dump import,
// loaded with <script src> only; it does nothing on pages without a
// form[data-dump-upload]. Without it the Import page says that sending
// files needs scripts turned on.
// - The start form (data-dump empty) first makes a new import (POST
//   /hub/import as JSON: folder, keep), the "Add more files" form names
//   its import in data-dump.
// - Each chosen file goes as its own raw request (the file as the body,
//   application/octet-stream) to /hub/import/<id>/items with name and, for
//   the files of a chosen or dropped folder, path (its relative folders).
//   A zip is unpacked by the hub. A refused file gets its line with the
//   hub's sentence and the rest go on.
// - The folder picker is shown where the browser can pick folders: it has
//   the webkitdirectory property and a fine pointer (a phone has neither a
//   folder picker nor a desktop to drop from; its file picker still takes
//   files and zips). Files and folders dropped onto a [data-dump-dropzone]
//   go the same way.
// - When all are sent the plan opens (the start form) or the page loads
//   again; when something was refused the lines stay with a link to the
//   plan. Text reaches the page only through textContent.
"use strict";

(function () {
  var LIMIT = 64000000;
  var REFUSALS = {
    401: "Please log in again.",
    403: "Refused: open the page again and retry.",
    404: "This import is finished or gone.",
    408: "The upload took too long and was stopped.",
    413: "Larger than 64 MB.",
    415: "This kind of file is not taken."
  };

  function clear(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  function line(list, text, refused) {
    var item = document.createElement("li");
    item.textContent = text;
    if (refused) {
      item.className = "refused";
    }
    list.appendChild(item);
    return item;
  }

  function words(form, text) {
    var element = form.querySelector("[data-dump-words]");
    if (element) {
      element.textContent = text;
    }
  }

  function query(pairs) {
    return pairs.filter(function (pair) {
      return pair[1] !== "";
    }).map(function (pair) {
      return encodeURIComponent(pair[0]) + "=" + encodeURIComponent(String(pair[1]));
    }).join("&");
  }

  function send(address, body, type) {
    return fetch(address, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": type, "Accept": "application/json" },
      body: body
    }).then(function (response) {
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
    if (reply.status === 0) {
      return "The hub could not be reached.";
    }
    if (reply.status === 401 || reply.status === 413) {
      return REFUSALS[reply.status];
    }
    return reply.answer.sentence || REFUSALS[reply.status] || "Refused.";
  }

  function relativeFolder(file) {
    var place = String(file.webkitRelativePath || "");
    var cut = place.lastIndexOf("/");
    return cut > 0 ? place.slice(0, cut) : "";
  }

  function picked(form) {
    var jobs = [];
    var files = form.querySelector("[data-dump-files]");
    var folder = form.querySelector("[data-dump-folder]");
    Array.prototype.forEach.call(files && files.files ? files.files : [], function (file) {
      jobs.push({ file: file, path: "" });
    });
    Array.prototype.forEach.call(folder && folder.files ? folder.files : [], function (file) {
      jobs.push({ file: file, path: relativeFolder(file) });
    });
    return jobs;
  }

  // The import the files go to: the form's own, or a new one.
  function target(form) {
    var known = form.getAttribute("data-dump");
    if (known) {
      return Promise.resolve({ id: known, fresh: false });
    }
    var base = form.querySelector('[name="folder"]');
    var keep = form.querySelector('[name="keep"]');
    var body = JSON.stringify({ folder: base ? base.value : "", keep: keep ? keep.checked : true });
    return send("/hub/import", body, "application/json").then(function (reply) {
      if (reply.status === 201 && reply.answer.id) {
        return { id: String(reply.answer.id), fresh: true };
      }
      throw new Error(refusal(reply));
    });
  }

  function one(id, job, list) {
    var file = job.file;
    var shown = (job.path ? job.path + "/" : "") + file.name;
    if (file.size > LIMIT) {
      line(list, shown + ": " + REFUSALS[413], true);
      return Promise.resolve(false);
    }
    var item = line(list, shown + ": sending…");
    var address = "/hub/import/" + encodeURIComponent(id) + "/items?" +
      query([["name", file.name], ["path", job.path]]);
    return send(address, file, "application/octet-stream").then(function (reply) {
      var answer = reply.answer;
      if (reply.status !== 201) {
        item.textContent = shown + ": " + refusal(reply);
        item.className = "refused";
        return false;
      }
      var made = (answer.items || []).length;
      var left = (answer.refused || []).length;
      var text = shown + ": received";
      if (made > 1 || left) {
        text = shown + ": unpacked into " + made + (made === 1 ? " file" : " files");
      }
      if (left) {
        text += ", " + left + " left out (see the plan)";
      }
      item.textContent = text + ".";
      return !left;
    });
  }

  function run(form, jobs) {
    var list = form.querySelector("[data-dump-list]");
    var button = form.querySelector('button[type="submit"]');
    clear(list);
    if (!jobs.length) {
      words(form, "Choose files first.");
      return;
    }
    if (button) {
      button.disabled = true;
    }
    words(form, "Sending " + jobs.length + (jobs.length === 1 ? " file…" : " files…"));
    target(form).then(function (where) {
      var clean = true;
      var sent = 0;
      return jobs.reduce(function (chain, job) {
        return chain.then(function () {
          return one(where.id, job, list).then(function (ok) {
            sent += 1;
            clean = clean && ok;
            words(form, "Sent " + sent + " of " + jobs.length + ".");
          });
        });
      }, Promise.resolve()).then(function () {
        var plan = "/hub/import/" + encodeURIComponent(where.id);
        if (clean) {
          if (where.fresh) {
            window.location.assign(plan);
          } else {
            window.location.reload();
          }
          return;
        }
        words(form, "Done; some files were not taken.");
        var link = document.createElement("a");
        link.className = "button";
        link.href = plan;
        link.textContent = "Check the plan";
        line(list, "").appendChild(link);
      });
    }).catch(function (error) {
      words(form, String(error && error.message ? error.message : "Refused."));
    }).then(function () {
      if (button) {
        button.disabled = false;
      }
    });
  }

  // --- folders dropped from the desktop ------------------------------------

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
      return Promise.resolve(Array.prototype.map.call(transfer.files || [], function (file) {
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

  function dropZone(zone, form) {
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
      if (zone.tagName === "DETAILS") {
        zone.open = true;
      }
      dropped(event.dataTransfer).then(function (found) {
        run(form, found);
      });
    });
  }

  function setUp() {
    var fine = !!(window.matchMedia && window.matchMedia("(any-pointer: fine)").matches);
    Array.prototype.forEach.call(document.querySelectorAll("form[data-dump-upload]"), function (form) {
      var folder = form.querySelector("[data-dump-folder]");
      var pick = form.querySelector("[data-dump-folder-pick]");
      if (folder && pick && "webkitdirectory" in folder && fine) {
        pick.hidden = false;
      }
      var hint = form.querySelector("[data-dump-drop-hint]");
      var zone = form.closest("[data-dump-dropzone]");
      if (zone) {
        dropZone(zone, form);
        if (hint && fine) {
          hint.hidden = false;
        }
      }
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        run(form, picked(form));
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setUp);
  } else {
    setUp();
  }
}());
