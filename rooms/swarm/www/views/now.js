// rooms/swarm/www/views/now.js — the "Now" view: what the room is doing this
// minute, how full the index is, what the server has left, the operator's
// buttons, the archives and what happened lately.

import {el, clear, fill, table, spark} from "../dom.js";
import {get, post} from "../api.js";
import {bytes, count, percent, span, ago, clock} from "../words.js";

const WHY = {
  crawl: "The crawler runs.",
  baseline: "The house is measured without the crawl first, so there is a before to compare with.",
  breaker: "The breaker is open: the server itself was in trouble.",
  operator: "You hold the crawl.",
  rotating: "A generation is ending: it is archived and a new one begins.",
  database: "The database does not answer yet.",
  starting: "The room is starting.",
};

function fact(name, value, note) {
  return el("div", {class: "sw-fact"}, el("span", {class: "sw-fact-name"}, name),
    el("strong", {class: "sw-fact-value"}, value), note ? el("span", {class: "sw-fact-note"}, note) : null);
}

function meter(value, limit, label) {
  return el("div", {class: "sw-meter"}, el("progress", {max: limit || 1, value: Math.min(value || 0, limit || 1)}),
    el("span", null, label));
}

async function press(word, extra, done) {
  try {
    await post("control", Object.assign({do: word}, extra || {}));
  } catch (error) {
    window.alert(error.message);
  }
  done();
}

function buttons(state, refresh) {
  const row = el("div", {class: "sw-buttons"});
  const add = (title, word, extra, cls) => row.append(el("button", {type: "button", class: "sw-button " + (cls || ""),
    on: {click: () => press(word, typeof extra === "function" ? extra() : extra, refresh)}}, title));
  if (state.phase === "baseline") add("End the baseline, start the crawl", "start", null, "sw-main");
  if (state.operator_hold) add("Let the crawl run", "run", null, "sw-main");
  else add("Hold the crawl", "hold");
  if (state.breaker.state !== "closed") add("Release the breaker", "release", null, "sw-main");
  if (!state.rotation) {
    add("End this generation now…", "rotate", () => {
      const typed = window.prompt("This ends generation " + state.generation + ": it is archived (or deleted, " +
        "when no archive can be written) and an empty index begins. It cannot be taken back.\n\n" +
        "Type the generation's number to go on.");
      return {generation: Number.parseInt(typed || "", 10) || -1};
    });
  }
  return row;
}

function events(list, now) {
  return table(["When", "What", "Numbers"], list.slice(0, 25).map((event) => {
    const numbers = Object.entries(event).filter(([name]) => name !== "t" && name !== "kind")
      .map(([name, value]) => name + " " + (/bytes|free|cap/.test(name) ? bytes(value) : value)).join(", ");
    return [ago(event.t, now), event.kind.replaceAll("_", " "), numbers];
  }));
}

// The archived generations, each with the button that puts it back into the living index.
function archives(state, refresh) {
  if (!state.archives.length) return null;
  const merge = state.merge || {};
  const said = merge.running ? "Archive " + merge.generation + " is being merged…"
    : merge.error ? "The merge of archive " + merge.generation + " failed."
    : merge.generation !== undefined ? "Archive " + merge.generation + " was merged: " + count(merge.new) +
      " torrents were new, of " + count(merge.read) + " read." : "";
  return [el("h2", null, "Archives"),
    table(["Generation", "Torrents", "Archive", "The database it came from", "Ended", ""], state.archives.map((meta) =>
      [meta.generation, count(meta.torrents), bytes(meta.bytes), bytes(meta.db_bytes), clock(meta.ended),
        el("button", {type: "button", class: "sw-button", disabled: Boolean(merge.running), on: {click: async () => {
          if (!window.confirm("Put the torrents of archived generation " + meta.generation + " back into the living index?")) return;
          try { await post("archives/" + meta.generation + "/merge"); } catch (error) { window.alert(error.message); }
          refresh();
        }}}, "Merge into the index")])),
    said ? el("p", {class: "sw-note"}, said) : null];
}

export function show(panel) {
  const body = el("div", {class: "sw-now"}, "…");
  panel.append(body);
  let timer = null;

  async function refresh() {
    let state, series, log;
    try {
      [state, series, log] = await Promise.all([get("state"), get("series?hours=1"), get("events")]);
    } catch (error) {
      clear(body).append(el("p", {class: "sw-error"}, error.message));
      return;
    }
    const now = state.now, last = state.latest, size = (last.db_bytes || 0) + (last.wal_bytes || 0);
    const whole = (last.mem_total || 0) + (last.swap_total || 0);
    const room = whole ? ((last.mem_avail || 0) + (last.swap_free || 0)) / whole : null;
    const baseline = state.phase === "baseline"
      ? "The baseline ends in " + span(state.baseline_until - now) + "." : null;
    fill(clear(body),
      el("p", {class: "sw-lead" + (state.valve[0] === "run" ? "" : " sw-held")},
        WHY[state.valve[1]] || state.valve.join(" "), baseline ? " " + baseline : ""),
      buttons(state, refresh),
      el("h2", null, "The index, generation " + state.generation),
      meter(size, state.cap_bytes, bytes(size) + " of " + bytes(state.cap_bytes) + " (database " +
        bytes(last.db_bytes) + ", journal " + bytes(last.wal_bytes) + ")"),
      el("div", {class: "sw-facts"},
        fact("Torrents", count(last.n_torrents), "the database's own estimate"),
        fact("Checked", count(last.n_swarm_health), "torrents with a verdict"),
        fact("Checks made", count(last.n_swarm_checks)),
        fact("Began", ago(state.generation_started, now)),
        fact("Crawler", last.bm_rss ? bytes(last.bm_rss) : "not running", last.bm_rss ? count(last.bm_q_pending || 0) + " in its queue" : null),
        fact("Prober", state.prober.seen && now - state.prober.seen < 120 ? count(last.probe_nodes) + " DHT nodes" : "not heard of",
          state.prober.paused ? "paused" : count(last.qc_flying) + " checks in flight")),
      el("h2", null, "The server"),
      el("div", {class: "sw-facts"},
        fact("Memory free", bytes(last.mem_avail), "of " + bytes(last.mem_total)),
        fact("Swap free", bytes(last.swap_free), "of " + bytes(last.swap_total)),
        fact("Free in all", percent(room), "the breaker opens under " + percent(state.breaker.headroom_open)),
        fact("Stood still for memory", (last.psi_mem_full60 ?? 0).toFixed(1) + " %", "of the last minute; the breaker opens at " + state.breaker.pressure_open + " %"),
        fact("Data disk free", bytes(last.disk_free), "the breaker opens under " + bytes(state.disk_floor)),
        fact("Tunnel's connection table", count(last.ct), "of " + count(last.ct_max))),
      el("div", {class: "sw-sparks"},
        el("figure", null, spark(series.v.mem_avail, "memory free"), el("figcaption", null, "memory free, last hour")),
        el("figure", null, spark(series.v.psi_mem_some60, "memory pressure"), el("figcaption", null, "waiting for memory")),
        el("figure", null, spark(series.v.db_bytes, "index size"), el("figcaption", null, "index size")),
        el("figure", null, spark(series.v.ct, "connections"), el("figcaption", null, "tunnel's connections"))),
      el("h2", null, "Generations"),
      state.history.length ? table(["Generation", "Ended", "Why", "Torrents", "Database", "Kept as"],
        state.history.slice().reverse().map((entry) => [entry.generation, clock(entry.ended), entry.why,
          count(entry.torrents), bytes(entry.db_bytes),
          entry.outcome === "archived" ? "archive of " + bytes(entry.archive_bytes) + " (" +
            percent(entry.archive_bytes / (entry.db_bytes || 1), 1) + ")" : "deleted (" + (entry.note || "no archive") + ")"]))
        : el("p", {class: "sw-note"}, "This is the first generation; none has ended yet."),
      archives(state, refresh),
      el("h2", null, "What happened"),
      events(log.events, now));
  }

  refresh();
  timer = window.setInterval(refresh, 15000);
  return () => window.clearInterval(timer);
}
