/* rooms/ai/www/workflows/workflows.js — the Workflows tab's script:
   (a) "Upload the chosen files" sends each chosen file as the raw body of
   PUT /ai/api/workflows/upload (one at a time, at most 64 MB each) and
   reloads the page when all are in; (b) while a run is going, its state
   line and the last lines of its log are refreshed every 3 s from
   /ai/api/runs, and the page reloads once when the run ends (to show the
   new outputs). Classic script; text is set with textContent only. */
(function () {
  "use strict";

  var EVERY = 3000;
  var LIMIT = 64 * 1024 * 1024;
  var WORDS = {running: "Running", finished: "Finished", failed: "Ended with an error",
               stopped: "Stopped"};
  var COMMANDS = {all: "Run everything", status: "Show progress", build: "Build the outputs again"};

  function wireUpload() {
    var form = document.getElementById("aiUpload");
    if (!form) {
      return;
    }
    var input = document.getElementById("aiFiles");
    var state = document.getElementById("aiUploadState");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var files = Array.prototype.slice.call(input.files || []);
      if (!files.length) {
        state.textContent = "Choose one or more files first.";
        return;
      }
      var button = form.querySelector("button");
      button.disabled = true;
      var done = 0;
      function next() {
        if (done >= files.length) {
          state.textContent = "All files are in.";
          window.location.reload();
          return;
        }
        var file = files[done];
        if (file.size > LIMIT) {
          state.textContent = file.name + " is larger than 64 MB and was not sent.";
          button.disabled = false;
          return;
        }
        state.textContent = "Sending " + file.name + " (" + (done + 1) + " of " + files.length + ")…";
        var query = new URLSearchParams({workflow: form.getAttribute("data-wf"),
                                         job: form.getAttribute("data-job"), name: file.name});
        fetch("/ai/api/workflows/upload?" + query.toString(), {
          method: "PUT", body: file, credentials: "same-origin",
          headers: {"Content-Type": "application/octet-stream"}
        }).then(function (response) {
          if (!response.ok) {
            return response.json().then(function (body) {
              throw new Error(body.sentence || ("HTTP " + response.status));
            }, function () { throw new Error("HTTP " + response.status); });
          }
          done += 1;
          next();
        }).catch(function (error) {
          state.textContent = file.name + " was not sent: " + error.message;
          button.disabled = false;
        });
      }
      next();
    });
  }

  function watchRun() {
    var line = document.getElementById("aiRunState");
    var log = document.getElementById("aiRunLog");
    if (!line || line.getAttribute("data-state") !== "running") {
      return;
    }
    function step() {
      fetch("/ai/api/runs", {credentials: "same-origin", headers: {"Accept": "application/json"}})
        .then(function (response) {
          if (!response.ok) {
            throw new Error("HTTP " + response.status);
          }
          return response.json();
        })
        .then(function (run) {
          line.textContent = (WORDS[run.state] || run.state) + ": " +
            (COMMANDS[run.command] || run.command) + " on " + run.job + ", " + run.workflow;
          if (log && log.getAttribute("data-mine") === "1") {
            log.textContent = run.tail || "";
            log.scrollTop = log.scrollHeight;
          }
          if (run.state === "running") {
            window.setTimeout(step, EVERY);
          } else {
            window.location.reload();
          }
        }, function () { window.setTimeout(step, EVERY * 3); });
    }
    window.setTimeout(step, EVERY);
  }

  wireUpload();
  watchRun();
}());
