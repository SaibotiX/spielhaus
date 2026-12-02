// rooms/vlc/www/ui/dom.js — building the page's elements. Everything the
// page shows is made here from elements and text, never from a string of
// markup: a film's name or a subtitle's line comes from a file that came
// from the internet, and as text it can only ever be text.

const SVG = 'http://www.w3.org/2000/svg';

// An element. props: attributes; `text` its text, `class` its class, a
// name beginning with "on" a listener, `hidden` and `disabled` as booleans.
export function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === 'text') node.textContent = value;
    else if (name === 'class') node.className = value;
    else if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else if (value === true) node.setAttribute(name, '');
    else node.setAttribute(name, String(value));
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

// Replace everything inside `node` with `children` (elements or strings).
export function fill(node, children) {
  node.replaceChildren(...children.filter(Boolean));
  return node;
}

// A drawing of 24 by 24 made of paths. fills: paths that are filled;
// lines: paths that are drawn as lines.
export function drawing({ fills = [], lines = [] }, name = '') {
  const node = document.createElementNS(SVG, 'svg');
  node.setAttribute('viewBox', '0 0 24 24');
  node.setAttribute('class', `vl-icon${name ? ` vl-icon-${name}` : ''}`);
  node.setAttribute('aria-hidden', 'true');
  for (const [paths, kind] of [[fills, 'vl-fill'], [lines, 'vl-line']]) {
    for (const d of paths) {
      const path = document.createElementNS(SVG, 'path');
      path.setAttribute('d', d);
      path.setAttribute('class', kind);
      node.append(path);
    }
  }
  return node;
}

// Seconds as a clock: 1:02:03, or 2:03 for less than an hour.
export function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '-:--';
  const whole = Math.floor(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = String(whole % 60).padStart(2, '0');
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}
