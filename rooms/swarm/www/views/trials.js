// rooms/swarm/www/views/trials.js — the "Trials" view: try the index in bulk
// and keep the result. A sample draws torrents by chance; a search trial
// runs the searches you type and checks their first answers twice over,
// once in the index's own order and once in the room's.

import {el, clear, fill, table} from "../dom.js";
import {get, post} from "../api.js";
import {bytes, count, percent, clock, span, STATES} from "../words.js";

function share(hits, total) {
  return total ? `${hits} of ${total} (${percent(hits / total)})` : "none";
}

function summaryOf(trial) {
  const s = trial.summary;
  if (!s) return trial.progress ? `running: ${trial.progress.done} done, ${trial.progress.waiting} to go` : "running";
  if (trial.kind === "sample") {
    return `seeded ${share(s.seeded, s.checked)}; where the index claimed seeders: ${share(s.claimed_seeded, s.claimed)}; ` +
      `where it claimed none: ${share(s.unclaimed_seeded, s.unclaimed)}; no answer for ${s.void}`;
  }
  return `first answers by the index's claim: seeded ${share(s.claim.seeded, s.claim.checked)}; ` +
    `by the room's order: seeded ${share(s.quality.seeded, s.quality.checked)}`;
}

export function show(panel) {
  const size = el("input", {type: "number", min: 1, max: 500, value: 100, class: "sw-short"});
  const queries = el("textarea", {rows: 4, class: "sw-area", placeholder: "one search a line"});
  const top = el("input", {type: "number", min: 1, max: 50, value: 10, class: "sw-short"});
  const note = el("p", {class: "sw-note"});
  const list = el("div"), detail = el("div");
  let timer = null;

  async function start(body) {
    note.textContent = "";
    try { await post("trials", body); } catch (error) { note.textContent = error.message; }
    refresh();
  }

  async function open(trial) {
    clear(detail).append(el("p", {class: "sw-note"}, "…"));
    try {
      const told = await get("trials/" + trial.id);
      fill(clear(detail), el("h2", null, "Trial " + trial.id),
        table(["Name", "Size", "The index claimed", "The check found", "Peers named / called / answered", "Took"],
          told.rows.map((row) => ({cls: "sw-state-" + row.state, cells: [
            el("span", {class: "sw-name", title: row.h}, row.name || "(gone from the index)"), bytes(row.size),
            row.claim_seeders === null ? "nothing" : count(row.claim_seeders) + " seeders",
            (STATES[row.state] || "?") + (row.state === 1 ? ` (${row.seeds}+)` : ""),
            `${row.peers_found} / ${row.tried} / ${row.connected}`, span(row.took_ms / 1000)]}))));
    } catch (error) {
      clear(detail).append(el("p", {class: "sw-error"}, error.message));
    }
  }

  async function refresh() {
    let told;
    try { told = await get("trials"); } catch (error) { clear(list).append(el("p", {class: "sw-error"}, error.message)); return; }
    clear(list).append(told.trials.length ? table(["Trial", "Generation", "Started", "What", "Result", ""],
      told.trials.map((trial) => [trial.id, trial.generation, clock(trial.started),
        trial.kind === "sample" ? "sample of " + trial.params.n
          : trial.params.queries.length + " search(es), first " + trial.params.top,
        summaryOf(trial),
        el("button", {type: "button", class: "sw-button", on: {click: () => open(trial)}}, "Look")]))
      : el("p", {class: "sw-note"}, "No trial yet."));
  }

  panel.append(
    el("div", {class: "sw-form-row"}, el("label", null, "Sample of ", size, " torrents drawn by chance"),
      el("button", {type: "button", class: "sw-button sw-main",
        on: {click: () => start({kind: "sample", n: Number.parseInt(size.value, 10) || 0})}}, "Run")),
    el("div", {class: "sw-form-col"}, el("label", null, "Searches, and the first ", top, " answers of each"), queries,
      el("button", {type: "button", class: "sw-button sw-main", on: {click: () => start({kind: "search",
        queries: queries.value.split("\n").map((text) => text.trim()).filter(Boolean),
        top: Number.parseInt(top.value, 10) || 0})}}, "Run")),
    note, list, detail);
  refresh();
  timer = window.setInterval(refresh, 5000);
  return () => window.clearInterval(timer);
}
