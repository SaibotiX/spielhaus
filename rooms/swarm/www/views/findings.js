// rooms/swarm/www/views/findings.js — the "Findings" view: the notebook read
// and judged. First the sentences (does it fit, what limits, who pays),
// then the numbers they come from: the server with and without the crawl,
// the room's own parts, the other rooms, the tunnel, the index, the quality
// of its answers.

import {el, clear, fill, table} from "../dom.js";
import {get} from "../api.js";
import {bytes, count, percent} from "../words.js";

const num = (value, digits, unit) => typeof value === "number" ? value.toFixed(digits ?? 1) + (unit || "") : "–";

function pair(title, read, base, crawl) {
  return [title, base ? read(base) : "–", crawl ? read(crawl) : "–"];
}

function containers(title, found, names, withSuggest) {
  const rows = names.filter((name) => found[name] && found[name].crawl).map((name) => {
    const c = found[name].crawl, b = found[name].baseline, s = found[name].suggest;
    return [name, bytes(c.mem_mean) + " / " + bytes(c.peak || c.mem_max), bytes(c.own_max), c.lim ? bytes(c.lim) : "none",
      num(c.cores, 2) + " / " + num(c.cores_max, 2), num(c.written_mb_day, 0, " MB"), count(c.pids_max),
      num(c.stall_mem_s_hour, 1) + (b ? " (was " + num(b.stall_mem_s_hour, 1) + ")" : ""),
      num(c.stall_cpu_s_hour, 1) + (b ? " (was " + num(b.stall_cpu_s_hour, 1) + ")" : ""),
      withSuggest ? (s ? s.mem_mb + " MB, " + s.pids + " processes" : "–") : c.oom];
  });
  return [el("h2", null, title),
    el("p", {class: "sw-note"}, "Memory counts cached files too, which the kernel gives back when it needs the room; " +
      "\"own\" is the programs' own memory, which it cannot give back."),
    rows.length ? table(["Container", "Memory: mean / highest", "Own, highest", "Its limit",
    "Processors: mean / highest", "Written a day", "Processes", "Stood still for memory (s/h)",
    "… for a processor (s/h)", withSuggest ? "Limit to set" : "Ended for memory"], rows)
    : el("p", {class: "sw-note"}, "No lines of the house's sampler for these hours yet (it writes one every two minutes).")];
}

function shares(title, rows) {
  return [el("h3", null, title), table(["", "Checked", "With a seed", "Share", "Between"], rows.map((row) =>
    [row.bucket, count(row.n), count(row.hits), percent(row.share), row.n ? percent(row.low) + " and " + percent(row.high) : "–"]))];
}

export function show(panel) {
  const days = el("select", null, [3, 7, 14, 30, 60].map((value) => el("option", {value, selected: value === 14}, "last " + value + " days")));
  const body = el("div", null, "…");

  async function refresh() {
    clear(body).append(el("p", {class: "sw-note"}, "Reading the notebook…"));
    let found, quality = null;
    try {
      found = await get("findings?days=" + days.value);
      try { quality = await get("quality?hours=" + days.value * 24); } catch (error) { quality = null; }
    } catch (error) {
      clear(body).append(el("p", {class: "sw-error"}, error.message));
      return;
    }
    const base = found.house.baseline, crawl = found.house.crawl;
    const beforeTitle = found.before === "since_boot" ? "Before the room" : "Baseline";
    const beforeNote = found.before === "since_boot"
      ? "The room began to crawl at once, so \"before\" is what the kernel had counted when the room first started: " +
        "the server's averages since its last boot (" + (base.hours / 24).toFixed(1) + " days), each other container's since it " +
        "started, and memory as it was at that moment."
      : found.before === "none" ? "There is no \"before\" to compare with yet." : null;
    const tb = found.tunnel.baseline, tc = found.tunnel.crawl, ix = found.index, bm = found.crawler;
    const others = Object.keys(found.others).sort();
    fill(clear(body),
      el("ul", {class: "sw-advice"}, found.advice.map((item) =>
        el("li", {class: "sw-" + item.level}, el("strong", null, item.about + ": "), item.sentence))),
      el("p", {class: "sw-note"}, `Hours measured: ${found.hours.baseline} of baseline, ${found.hours.crawl} of crawl, ` +
        `${found.hours.held} held. The breaker opened ${found.breaker.opened} time(s).`),
      el("h2", null, "The server"),
      beforeNote ? el("p", {class: "sw-note"}, beforeNote) : null,
      table(["", beforeTitle, "With the crawl"], [
        pair("Memory free, mean / lowest", (h) => bytes(h.mem_avail_mean) + " / " + bytes(h.mem_avail_min), base, crawl),
        pair("Swap in use, mean / highest", (h) => bytes(h.swap_used_mean) + " / " + bytes(h.swap_used_max), base, crawl),
        pair("Free memory and swap at the lowest", (h) => percent(h.headroom_min), base, crawl),
        pair("All of it stood still for memory", (h) => num(h.stall_mem_full, 2, " % of the time"), base, crawl),
        pair("Something waited for memory", (h) => num(h.stall_mem_some, 2, " %"), base, crawl),
        pair("Something waited for a processor", (h) => num(h.stall_cpu_some, 1, " %"), base, crawl),
        pair("Something waited for the disk", (h) => num(h.stall_io_some, 1, " %"), base, crawl),
        pair("Processors busy", (h) => num(h.cpu_busy, 0, " %"), base, crawl),
        pair("Pages to and from swap", (h) => num(h.swap_pages_s, 0, " a second"), base, crawl),
        pair("Load, mean / highest", (h) => num(h.load1_mean, 2) + " / " + num(h.load1_max, 2), base, crawl),
        pair("Processes ended for memory (anybody's)", (h) => count(h.oom_kills), base, crawl)]),
      containers("The room's own parts", found.room, ["swarm-crawl", "swarm-db", "swarm-probe", "swarm"], true),
      containers("The tunnel and the other rooms", found.others, others, false),
      el("h2", null, "The tunnel"),
      table(["", "Baseline", "With the crawl"], [
        pair("Down / up", (t) => num(t.mbit_down, 2) + " / " + num(t.mbit_up, 2) + " Mbit/s", tb, tc),
        pair("Busiest hour", (t) => num(t.mbit_busiest_hour, 2, " Mbit/s"), tb, tc),
        pair("Through the VPN a day", (t) => num(t.gb_day, 1, " GB"), tb, tc),
        pair("Packets", (t) => count(t.packets_s) + " a second", tb, tc),
        pair("Connection table, highest", (t) => count(t.table_max) + " of " + count(t.table_limit), tb, tc)]),
      el("h2", null, "The crawler and the index"),
      bm || ix ? table(["", ""], [
        ["Torrents written", bm ? count(bm.torrents_hour) + " an hour" : "–"],
        ["bitmagnet's memory, mean / highest", bm ? bytes(bm.rss_mean) + " / " + bytes(bm.rss_max) : "–"],
        ["bitmagnet's processors", bm ? num(bm.cores, 2) : "–"],
        ["Questions to the DHT", bm ? count(bm.dht_questions_s) + " a second, " + percent(bm.dht_unanswered) + " unanswered" : "–"],
        ["Descriptions it could not fetch", bm ? percent(bm.descriptions_lost) : "–"],
        ["Longest classifier queue", bm ? count(bm.queue_max) : "–"],
        ["Index size", ix ? bytes(ix.bytes) + " (" + percent(ix.cap_share) + " of the cap)" : "–"],
        ["Torrents / bytes a torrent", ix ? count(ix.torrents) + " / " + bytes(ix.bytes_per_torrent) : "–"],
        ["Growth", ix && ix.bytes_day ? bytes(ix.bytes_day) + " a day; " + ix.days_per_generation + " days a generation" : "–"],
        ["An archive against its database", ix && ix.archive_share ? percent(ix.archive_share, 1) : "no generation archived yet"],
        ["Largest tables", ix ? Object.entries(ix.tables).sort((a, b) => b[1] - a[1]).slice(0, 5)
          .map(([name, size]) => name + " " + bytes(size)).join(", ") : "–"]])
        : el("p", {class: "sw-note"}, "The crawler has not run in these days."),
      el("h2", null, "The quality of the index"),
      quality ? [
        el("p", {class: "sw-note"}, `${count(quality.health.checked)} of about ${count(quality.torrents)} torrents have a verdict ` +
          `(${percent(quality.coverage)}); ${count(quality.health.dead)} of them are dead ends by the room's rule; ` +
          `${count(quality.health.due)} wait for their next check. A check took ${count(quality.cost.took_ms)} ms; ` +
          `${percent(quality.cost.answered_share)} of the peers called answered, ${percent(quality.cost.refused_share)} hung up.`),
        shares("How much is alive, and how far the index's own claim holds", [
          Object.assign({bucket: "drawn by chance from the whole index"}, quality.audit),
          Object.assign({bucket: "the index claims seeders"}, quality.claim.claimed),
          Object.assign({bucket: "the index claims none"}, quality.claim.unclaimed)]),
        shares("A verdict \"seeded\", looked at again after…", quality.decay),
        shares("A verdict without a seed, looked at again after…", quality.revival),
        shares("By the torrent's age in the index", quality.by_age)]
        : el("p", {class: "sw-note"}, "No index to count right now."));
  }

  days.addEventListener("change", refresh);
  panel.append(el("div", {class: "sw-form-row"}, days,
    el("button", {type: "button", class: "sw-button", on: {click: refresh}}, "Read again")), body);
  refresh();
  return null;
}
