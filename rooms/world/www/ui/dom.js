// rooms/world/www/ui/dom.js — how the game's windows are built: elements made
// one by one, text set as text. Nothing here or anywhere in the page turns a
// string into markup, so a word from a book or an answer from the AI can
// never become part of the page's structure.

// An element: el('button', {class: 'wd-button', text: 'Close', onclick: f},
// [children]). `class` and `text` are what they say; a name starting with
// "on" listens for that event; anything else is set as an attribute.
export function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === 'class') node.className = value;
    else if (name === 'text') node.textContent = value;
    else if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? '' : value);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

// Empty a node.
export function clear(node) {
  node.replaceChildren();
}
