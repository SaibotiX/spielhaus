// rooms/hub2/www/ai/workflows.js — the Workflows page /hub/ai/workflows,
// loaded with <script src> only and only on that page; it does nothing
// without #aiFlows.
// - The list (#aiFlowList) comes from GET /hub/api/ai/workflows: each
//   workflow with its description and its jobs, each job with a Run
//   button (POST /hub/api/ai/runs {"workflow","job","command":"all"}).
// - The run (#aiRun) shows the current run's state and the end of its log
//   (the same answer's "run"); while a run is going the answer is asked
//   for again every three seconds (only while the page is visible), and
//   Stop (#aiRunStop) POSTs /hub/api/ai/runs/stop.
// - New workflow (#aiFlowNew) POSTs /hub/api/ai/workflows {"name"}; Claude
//   in the Terminal tab fills it in.
// - The line #aiFlowState carries the answers; a lost login says "Log in
//   again.". Text reaches the page only through textContent.
"use strict";

(function () {
  var POLL_MS = 3000;
  var LOGIN = "Log in again.";
  var SAY = {
    no_link: "The AI room cannot be reached.",
    busy: "Another run is going: wait for it or stop it first.",
    unknown: "That workflow or job is gone; reload the page.",
    exists: "A workflow of that name exists already.",
    bad_name: "Use letters, digits, dot, dash and underscore only (64 at most).",
    no_run: "No run is going."
  };
  var STATES = { running: "Running", finished: "Finished", failed: "Failed",
                 stopped: "Stopped" };

  var section = document.getElementById("aiFlows");
  if (!section) {
    return;
  }
  var line = document.getElementById("aiFlowState");
  var list = document.getElementById("aiFlowList");
  var runBox = document.getElementById("aiRun");
  var runWhat = document.getElementById("aiRunWhat");
  var runLog = document.getElementById("aiRunLog");
  var stop = document.getElementById("aiRunStop");
  var form = document.getElementById("aiFlowNew");
  var nameField = document.getElementById("aiFlowName");
  var running = false;
  var timer = null;

  function say(text) {
    if (line) {
      line.textContent = text;
    }
  }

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

  function good(reply) {
    return reply.status >= 200 && reply.status < 300;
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
    return "The hub refused this; reload the page and try again.";
  }

  function make(tag, className, text) {
    var element = document.createElement(tag);
    if (className) {
      element.className = className;
    }
    if (text !== undefined) {
      element.textContent = text;
    }
    return element;
  }

  function clear(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  function showList(workflows) {
    clear(list);
    workflows.forEach(function (flow) {
      if (!flow || typeof flow.id !== "string") {
        return;
      }
      var item = make("li", "document ai-flow");
      item.appendChild(make("p", "title", flow.id));
      if (flow.description) {
        item.appendChild(make("p", "meta", String(flow.description)));
      }
      var jobs = Array.isArray(flow.jobs) ? flow.jobs : [];
      if (!jobs.length) {
        item.appendChild(make("p", "hint", "No job yet: ask Claude above to make one."));
      }
      var jobList = make("ul", "ai-jobs");
      jobs.forEach(function (job) {
        var row = make("li", "ai-job");
        row.appendChild(make("span", "ai-job-name", String(job)));
        var button = make("button", "", "Run");
        button.type = "button";
        button.disabled = running;
        button.setAttribute("data-workflow", flow.id);
        button.setAttribute("data-job", String(job));
        button.setAttribute("aria-label", "Run " + flow.id + " " + job);
        row.appendChild(button);
        jobList.appendChild(row);
      });
      if (jobs.length) {
        item.appendChild(jobList);
      }
      list.appendChild(item);
    });
    if (!list.firstChild) {
      list.appendChild(make("li", "document quiet", "No workflow yet."));
    }
  }

  function showRun(run) {
    var state = run && typeof run.state === "string" ? run.state : "idle";
    running = state === "running";
    Array.prototype.forEach.call(list.querySelectorAll("button[data-job]"), function (button) {
      button.disabled = running;
    });
    if (!runBox) {
      return;
    }
    runBox.hidden = state === "idle" || !STATES[state];
    if (runBox.hidden) {
      return;
    }
    var what = STATES[state] + ": " + (run.workflow || "") + " / " + (run.job || "");
    if (run.command) {
      what += " (" + run.command + ")";
    }
    if (state === "failed" && typeof run.exit === "number") {
      what += ", exit " + run.exit;
    }
    if (run.stopping) {
      what += ", stopping";
    }
    runWhat.textContent = what + ".";
    runLog.textContent = typeof run.tail === "string" ? run.tail : "";
    runLog.hidden = !runLog.textContent;
    runLog.scrollTop = runLog.scrollHeight;
    if (stop) {
      stop.hidden = !running;
    }
  }

  // The list and the run; `polling` draws the run only, and the list
  // again when the run has just ended. Resolves true when it loaded.
  function load(polling) {
    window.clearTimeout(timer);
    timer = null;
    return request("/hub/api/ai/workflows").then(function (reply) {
      if (!good(reply)) {
        say(refusal(reply));
        return false;
      }
      var wasRunning = running;
      var workflows = Array.isArray(reply.answer.workflows) ? reply.answer.workflows : [];
      if (!polling) {
        showList(workflows);
      }
      showRun(reply.answer.run);
      if (polling && wasRunning && !running) {
        showList(workflows);
      }
      schedule();
      return true;
    });
  }

  function schedule() {
    window.clearTimeout(timer);
    timer = null;
    if (running && document.visibilityState !== "hidden") {
      timer = window.setTimeout(function () {
        load(true);
      }, POLL_MS);
    }
  }

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && running) {
      load(true);
    }
  });

  list.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("button[data-job]") : null;
    if (!button || button.disabled) {
      return;
    }
    button.disabled = true;
    say("Starting the run…");
    request("/hub/api/ai/runs", { workflow: button.getAttribute("data-workflow"),
                                  job: button.getAttribute("data-job"), command: "all" })
      .then(function (reply) {
        if (good(reply)) {
          say("The run started.");
          showRun(reply.answer);
          load(true);
        } else {
          button.disabled = false;
          say(refusal(reply));
        }
      });
  });

  if (stop) {
    stop.addEventListener("click", function () {
      stop.disabled = true;
      request("/hub/api/ai/runs/stop", {}).then(function (reply) {
        stop.disabled = false;
        say(good(reply) ? "Stopping the run…" : refusal(reply));
        load(true);
      });
    });
  }

  if (form && nameField) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var name = nameField.value.trim();
      if (!name) {
        return;
      }
      request("/hub/api/ai/workflows", { name: name }).then(function (reply) {
        if (good(reply)) {
          nameField.value = "";
          load(false).then(function (loaded) {
            if (loaded) {
              say("Workflow " + name + " made: ask Claude above to fill it in.");
            }
          });
        } else {
          say(refusal(reply));
        }
      });
    });
  }

  say("Loading the workflows…");
  load(false).then(function (loaded) {
    if (loaded) {
      say("");
    }
  });
}());
