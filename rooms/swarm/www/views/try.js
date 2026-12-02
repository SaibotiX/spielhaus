// rooms/swarm/www/views/try.js — the "Try" view: search the index as you
// would, and have the answers checked while you wait. Beside every answer
// stands what the index itself claims (its seeders number) and what a
// check found, so a dead end shows as one.

import {el, clear, table} from "../dom.js";
import {get, post} from "../api.js";
import {bytes, count, ago, verdict, STATES, STATE_MEANS} from "../words.js";

const ORDERS = [["quality", "the room's order: seeded first"], ["claim", "the index's own claim (its seeders number)"],
                ["relevance", "how well the words match"]];

export function show(panel) {
  const query = el("input", {type: "search", name: "q", class: "sw-search", placeholder: "words, or a full hash",
                             maxlength: 200, autofocus: true});
  const order = el("select", {name: "order"}, ORDERS.map(([value, title]) => el("option", {value}, title)));
  const out = el("div", {class: "sw-results"});
  const summary = el("p", {class: "sw-note"});
  let results = [], now = 0, polling = null;

  function draw() {
    clear(out);
    if (!results.length) { out.append(el("p", {class: "sw-note"}, "Nothing found.")); return; }
    out.append(table(["Name", "Size", "Kind", "Found", "The index claims", "A check found"], results.map((row) => ({
      cls: row.check ? "sw-state-" + row.check.state : "",
      cells: [el("span", {class: "sw-name", title: row.h}, row.name), bytes(row.size), row.type || "–",
        ago(row.found, now),
        row.claim.seeders === null ? "nothing" : count(row.claim.seeders) + " seeders, " + count(row.claim.leechers) + " leechers",
        el("span", {title: row.check ? STATE_MEANS[row.check.state] : ""}, row.pending ? "checking…" : verdict(row.check, now))],
    }))));
  }

  function sum() {
    const checked = results.filter((row) => row.fresh);
    if (!checked.length) { summary.textContent = ""; return; }
    const seeded = checked.filter((row) => row.check && row.check.state === 1).length;
    const claimed = checked.filter((row) => (row.claim.seeders || 0) > 0);
    const dead = claimed.filter((row) => !(row.check && row.check.state === 1)).length;
    summary.textContent = `Checked just now: ${checked.length}. With a seed that answered: ${seeded}. ` +
      `The index claimed seeders for ${claimed.length} of them; ${dead} of those were dead ends.`;
  }

  async function search(event) {
    if (event) event.preventDefault();
    window.clearInterval(polling);
    summary.textContent = "";
    clear(out).append(el("p", {class: "sw-note"}, "Searching…"));
    try {
      const told = await get("search?limit=25&order=" + encodeURIComponent(order.value) + "&q=" + encodeURIComponent(query.value));
      results = told.results; now = told.now;
      draw();
    } catch (error) {
      clear(out).append(el("p", {class: "sw-error"}, error.message));
    }
  }

  async function check() {
    if (!results.length) return;
    window.clearInterval(polling);
    let ticket;
    try {
      ticket = (await post("checks", {hashes: results.map((row) => row.h)})).ticket;
    } catch (error) {
      summary.textContent = error.message;
      return;
    }
    results.forEach((row) => { row.pending = true; row.fresh = false; });
    draw();
    const asked = Date.now();
    polling = window.setInterval(async () => {
      let told;
      try { told = await get("checks/" + ticket); } catch (error) { window.clearInterval(polling); return; }
      now = told.now;
      for (const row of results) {
        if (!(row.h in told.results)) continue;
        const found = told.results[row.h];
        row.pending = false;
        row.fresh = found !== null;
        if (found) row.check = {state: found.state, at: now, seeds: found.seeds, misses: found.misses,
                                connected: found.connected, peers_found: found.peers_found};
      }
      draw(); sum();
      if (told.finished) { window.clearInterval(polling); return; }
      const waited = (Date.now() - asked) / 1000;
      if (!Object.keys(told.results).length && waited > 15) {
        // nothing came back: say what the prober last said of itself instead of waiting in silence
        const prober = told.prober || {};
        summary.textContent = "No check came back yet. " + (prober.paused ? "The prober is paused (the breaker, or a generation is ending)."
          : prober.heard === null || prober.heard > 120 ? "The prober was not heard of lately: is its container running?"
          : "The prober knows " + (prober.nodes || 0) + " DHT nodes" + ((prober.nodes || 0) < 8 ? ": too few to ask anybody. Is the tunnel up?" : "."));
        if (waited > 180) {
          window.clearInterval(polling);
          results.forEach((row) => { row.pending = false; });
          draw();
          return;
        }
      }
    }, 1500);
  }

  panel.append(
    el("form", {class: "sw-form-row", on: {submit: search}}, query, order,
      el("button", {type: "submit", class: "sw-button sw-main"}, "Search"),
      el("button", {type: "button", class: "sw-button", on: {click: check}}, "Check these now")),
    el("p", {class: "sw-note"}, "A check asks the DHT who has the torrent and calls some of those peers: ",
      Object.entries(STATES).map(([number, name]) => name + " = " + STATE_MEANS[number]).join("; "), "."),
    summary, out);
  return () => window.clearInterval(polling);
}
