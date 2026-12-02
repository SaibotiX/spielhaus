// rooms/swarm/www/words.js — numbers and states as a person reads them.

export const STATES = {1: "seeded", 2: "partial", 3: "unreachable", 4: "silent"};
export const STATE_MEANS = {
  1: "a peer with every piece answered",
  2: "peers answered, none of them complete",
  3: "the DHT named peers, none answered",
  4: "the DHT named no peer",
};

export function bytes(value) {
  if (typeof value !== "number") return "–";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return (index === 0 || value >= 100 ? value.toFixed(0) : value.toFixed(1)) + " " + units[index];
}

export function count(value) {
  return typeof value === "number" ? Math.round(value).toLocaleString("en") : "–";
}

export function percent(share, digits) {
  return typeof share === "number" ? (share * 100).toFixed(digits === undefined ? 0 : digits) + " %" : "–";
}

export function span(seconds) {
  if (typeof seconds !== "number") return "–";
  seconds = Math.max(0, seconds);
  if (seconds < 90) return Math.round(seconds) + " s";
  if (seconds < 5400) return Math.round(seconds / 60) + " min";
  if (seconds < 172800) return (seconds / 3600).toFixed(1) + " h";
  return (seconds / 86400).toFixed(1) + " days";
}

export function ago(moment, now) {
  return typeof moment === "number" && moment > 0 ? span(now - moment) + " ago" : "never";
}

export function clock(moment) {
  if (typeof moment !== "number" || moment <= 0) return "–";
  return new Date(moment * 1000).toLocaleString(undefined, {dateStyle: "short", timeStyle: "short"});
}

// What a check found, in one short phrase.
export function verdict(check, now) {
  if (!check) return "not checked yet";
  const name = STATES[check.state] || "?";
  if (check.state === 1) return `seeded (${check.seeds}+ seed${check.seeds === 1 ? "" : "s"}), ${ago(check.at, now)}`;
  const tail = check.misses >= 3 ? `, ${check.misses} checks without a seed` : "";
  return `${name}, ${ago(check.at, now)}${tail}`;
}
