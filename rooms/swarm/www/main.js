// rooms/swarm/www/main.js — the Swarm room's page: a head with the room's
// state in one line, and four views (Now, Try, Trials, Findings). Each view
// is a module that fills the one panel when it is chosen.

import {el, clear} from "./dom.js";
import {get} from "./api.js";
import {show as showNow} from "./views/now.js";
import {show as showTry} from "./views/try.js";
import {show as showTrials} from "./views/trials.js";
import {show as showFindings} from "./views/findings.js";

const VIEWS = [["now", "Now", showNow], ["try", "Try", showTry], ["trials", "Trials", showTrials],
               ["findings", "Findings", showFindings]];
const root = document.getElementById("swRoom");
const line = el("p", {class: "sw-line"}, "…");
const panel = el("section", {class: "sw-panel"});
const tabs = el("nav", {class: "sw-tabs"});
let leave = null;                       // what the view on screen wants done when it is left

function choose(name) {
  if (typeof leave === "function") leave();
  for (const tab of tabs.children) tab.classList.toggle("sw-on", tab.dataset.view === name);
  const found = VIEWS.find((view) => view[0] === name) || VIEWS[0];
  leave = found[2](clear(panel)) || null;
  window.history.replaceState(null, "", "#" + found[0]);
}

function headline(state) {
  const valve = state.valve[0] === "run" ? "crawling" : "held (" + state.valve[1] + ")";
  const breaker = state.breaker.state === "closed" ? "" : " · breaker " + state.breaker.state;
  line.textContent = `generation ${state.generation} · ${valve}${breaker}`;
  line.classList.toggle("sw-warn", state.breaker.state !== "closed");
}

async function tick() {
  try { headline(await get("state")); } catch (error) { line.textContent = error.message; }
}

for (const [name, title] of VIEWS) {
  const tab = el("button", {type: "button", class: "sw-tab", on: {click: () => choose(name)}}, title);
  tab.dataset.view = name;
  tabs.append(tab);
}
root.append(
  el("header", {class: "sw-head"},
    el("h1", {class: "sw-title"}, "Swarm"), line,
    el("form", {method: "post", action: "/swarm/logout", class: "sw-out"},
      el("button", {type: "submit", class: "sw-button"}, "Log out"))),
  tabs, panel);
choose((window.location.hash || "#now").slice(1));
tick();
window.setInterval(tick, 15000);
