// rooms/swarm/www/dom.js — the page's few helpers for making elements. Every
// text goes in as text (textContent), never as markup: what the page shows
// are names that strangers gave their torrents.

const SVG = "http://www.w3.org/2000/svg";

// el("p", {class: "sw-note"}, "text", otherElement, ...)
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name === "on") for (const [event, handler] of Object.entries(value)) node.addEventListener(event, handler);
    else node.setAttribute(name, value === true ? "" : String(value));
  }
  return fill(node, children);
}

// fill(node, a, [b, [c, null]], "text"): append children however deeply they are listed; nothing for
// null, undefined and false. (The browser's own append() would write a list out as text.)
export function fill(node, ...children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
  return node;
}

// table(["A", "B"], [[1, 2], [3, el(...)]]): a table with a head; a cell may be text or an element
export function table(heads, rows, cls) {
  return el("table", {class: "sw-table " + (cls || "")},
    el("thead", null, el("tr", null, heads.map((head) => el("th", null, head)))),
    el("tbody", null, rows.map((row) => el("tr", row.cls ? {class: row.cls} : null,
      (row.cells || row).map((cell) => el("td", null, cell))))));
}

// A small line chart of numbers (gaps where a value is missing).
export function spark(values, title) {
  const width = 220, height = 44, known = values.filter((value) => typeof value === "number");
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("class", "sw-spark");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", title);
  if (known.length < 2) return svg;
  const low = Math.min(...known), high = Math.max(...known), span = high - low || 1;
  let points = "";
  values.forEach((value, index) => {
    if (typeof value !== "number") return;
    const x = (index / (values.length - 1)) * (width - 2) + 1;
    const y = height - 3 - ((value - low) / span) * (height - 6);
    points += `${x.toFixed(1)},${y.toFixed(1)} `;
  });
  const line = document.createElementNS(SVG, "polyline");
  line.setAttribute("points", points.trim());
  line.setAttribute("class", "sw-spark-line");
  svg.append(line);
  return svg;
}
