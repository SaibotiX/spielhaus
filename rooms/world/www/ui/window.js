// rooms/world/www/ui/window.js — a window of the game: a sheet over the
// world with a title and a way to close it. A game's own screens are
// windows, and so is what a feature of a place opens (a projector's). What
// the player carries about is no window: that is on the phone (phone/).

import { el } from './dom.js';

// Open a window in `layer`. {title, wide?, closable?, onclose?}. Answers
// {body, close}: fill `body`; close() takes the window away (and calls
// onclose once).
export function openWindow(layer, { title, wide = false, closable = true, onclose = () => {} }) {
  let open = true;
  const body = el('div', { class: 'wd-window-body' });
  const close = () => {
    if (!open) return;
    open = false;
    backdrop.remove();
    onclose();
  };
  const bar = el('div', { class: 'wd-window-bar' }, [
    el('h2', { class: 'wd-window-title', text: title }),
    closable && el('button', { class: 'wd-icon-button', type: 'button', 'aria-label': 'Close', text: '×', onclick: close }),
  ]);
  const sheet = el('section', { class: wide ? 'wd-window wd-wide' : 'wd-window', role: 'dialog', 'aria-label': title }, [bar, body]);
  const backdrop = el('div', { class: 'wd-backdrop' }, [sheet]);
  layer.append(backdrop);
  return { body, close, closable };
}
