// rooms/world/www/apps/radio/app.js — the phone's Radio: the radio's own
// panel (radio/panel.js) on the phone's screen. The radio itself plays
// beside the game and knows nothing of the phone; this app only shows it.

import { radioPanel } from '../../radio/panel.js';
import { drawBlivet } from '../../shapes/blivet.js';
import { LINE } from '../../shapes/colors.js';
import { el } from '../../ui/dom.js';

const FORK = ['#ffe08a', '#d99a1f'];
const AI_USE = 'The AI picks what fits your wish from the music of the house, and may have an album or two fetched.';

// The app's sign: a tuning fork that is a devil's fork, and what it sounds.
function sign(ctx, { x, y, size }) {
  drawBlivet(ctx, { x: x + size * 0.32, y: y + size * 0.06, width: size * 0.36, height: size * 0.9,
    colors: FORK, line: LINE, lineWidth: 1.4 });
  ctx.strokeStyle = LINE;
  ctx.lineWidth = 1.8;
  ctx.lineCap = 'round';
  for (const side of [-1, 1]) {
    for (const reach of [0.3, 0.44]) {
      ctx.beginPath();
      ctx.arc(x + size / 2, y + size * 0.36, size * reach, side > 0 ? -0.6 : Math.PI - 0.6, side > 0 ? 0.6 : Math.PI + 0.6);
      ctx.stroke();
    }
  }
}

// The app (phone/phone.js says what one is). radio, wishes: the page's
// radio and its wishes (main.js makes them).
export function radioApp(radio, wishes) {
  return {
    id: 'radio',
    name: 'Radio',
    sign,
    screens: { '': { build: (view) => radioPanel(view.body, radio, wishes) } },
    // what the radio adds to the Settings' pages (apps/settings)
    settings: {
      ai(box) {
        box.append(el('p', { class: 'wd-label', text: 'A wish for the radio' }), el('p', { class: 'wd-muted', text: AI_USE }));
      },
    },
  };
}
