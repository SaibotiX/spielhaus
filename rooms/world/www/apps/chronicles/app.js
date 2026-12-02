// rooms/world/www/apps/chronicles/app.js — the phone's Chronicles: what the
// player has won. A page of badges, one for every keeper beaten, each a
// small impossible triangle in its own colours with what it was won for; over
// them, what the games have to say about the player so far.

import { LINE } from '../../shapes/colors.js';
import { drawTribar } from '../../shapes/tribar.js';
import { clear, el } from '../../ui/dom.js';
import { picture } from '../../ui/picture.js';

const MEDALS = [
  ['#ffe08a', '#ffc94d', '#d99a1f'], ['#b3e6ff', '#6fc3e8', '#2f86c0'],
  ['#ffc2b0', '#f0654a', '#a8322f'], ['#c9f2b0', '#7fbf73', '#3f8a5c'],
];
const NONE = 'No badges yet. Follow the road out of the oasis: whoever waits along it has one to give.';

function medal(index) {
  return picture(72, 63, (ctx) => drawTribar(ctx, { x: 3, y: 3, size: 66, colors: MEDALS[index % MEDALS.length],
    line: LINE, lineWidth: 2 }), 'wd-medal');
}

// The app's sign: a badge.
function sign(ctx, { x, y, size }) {
  drawTribar(ctx, { x, y: y + size * 0.07, size, colors: MEDALS[0], line: LINE, lineWidth: 1.6 });
}

// state.badges: [{badge, title, first_won, wins, best_seconds}]
// (best_seconds is 0 for a game that is not played against the clock);
// state.record: what the games have to say, a sentence each.
function fill(body, state) {
  for (const line of state.record) body.append(el('p', { class: 'wd-muted', text: line }));
  if (state.badges.length === 0) {
    body.append(el('p', { class: 'wd-muted', text: NONE }));
    return;
  }
  const list = el('ul', { class: 'wd-badges' });
  state.badges.forEach((badge, index) => {
    const wins = badge.wins === 1 ? 'won once' : `won ${badge.wins} times`;
    const fastest = badge.best_seconds > 0 ? `, fastest in ${badge.best_seconds} s` : '';
    list.append(el('li', { class: 'wd-badge' }, [
      medal(index),
      el('div', {}, [
        el('h3', { class: 'wd-badge-name', text: badge.badge }),
        el('p', { class: 'wd-muted', text: `${badge.title} · ${badge.first_won.slice(0, 10)}` }),
        el('p', { class: 'wd-muted', text: `${wins}${fastest}` }),
      ]),
    ]));
  });
  body.append(list);
}

// The app (phone/phone.js says what one is). state: the server's answer to
// /world/api/state, which the games keep up to date after every win.
export function chronicles(state) {
  return {
    id: 'chronicles',
    name: 'Chronicles',
    sign,
    screens: {
      '': {
        build: (view) => ({
          // drawn anew whenever it comes into sight: a badge may have been won meanwhile
          show() {
            clear(view.body);
            fill(view.body, state);
          },
        }),
      },
    },
  };
}
