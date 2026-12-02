// rooms/world/www/phone/kit.js — what an app builds its screens from, so that
// the same thing looks and behaves the same on every screen of the phone: a
// field that leads on to another screen, a number with its name, an app's
// sign on its plate. An app may put anything else into its screen as well
// (the windows of the game are built from ui/dom.js, and so are these); the
// phone's style sheet gives the game's own buttons and fields the phone's
// looks while they are shown on it.

import { LINE } from '../shapes/colors.js';
import { el } from '../ui/dom.js';
import { picture } from '../ui/picture.js';
import { regular, trace } from '../shapes/polybar.js';

const PLATE = { width: 74, height: 84 };     // an app's sign with its plate, in CSS pixels
const PLATE_FILL = '#fff3d6';
const SIGN = 0.56;           // the sign's box, as a share of the plate's height

// A field that leads on: a button over the whole width with a name and,
// under it, what lies behind it. press(): what it does (as a rule
// view.go(path)).
export function lead({ label, about = '', press }) {
  return el('button', { class: 'wd-phone-lead', type: 'button', onclick: press }, [
    el('span', { class: 'wd-phone-lead-label', text: label }),
    about && el('span', { class: 'wd-phone-lead-about', text: about }),
  ]);
}

// A number with its name. Answers {node, set(value)}; a number is written
// with its thousands apart.
export function figure(label) {
  const value = el('span', { class: 'wd-phone-figure-value' });
  const node = el('div', { class: 'wd-phone-figure' }, [el('span', { class: 'wd-phone-figure-label', text: label }), value]);
  return { node, set(number) { value.textContent = Number(number).toLocaleString(); } };
}

// An app's sign on its plate, a six-sided tile: what stands on the home
// screen. sign(ctx, {x, y, size}): draws the app's sign into that square.
export function plate(sign) {
  return picture(PLATE.width, PLATE.height, (ctx, { width, height }) => {
    const tile = regular(6, width / 2, height / 2, height / 2 - 3);
    ctx.fillStyle = 'rgba(20, 30, 40, 0.22)';
    trace(ctx, tile.map(([x, y]) => [x, y + 3]));
    ctx.fill();
    trace(ctx, tile.map(([x, y]) => [x, y - 1]));
    ctx.fillStyle = PLATE_FILL;
    ctx.fill();
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.stroke();
    const size = height * SIGN;
    sign(ctx, { x: (width - size) / 2, y: (height - size) / 2 - 1, size });
  }, 'wd-phone-plate');
}
