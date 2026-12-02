// rooms/world/www/apps/stats/app.js — the phone's Stats: the numbers the room
// keeps about the player, each with its name. Which numbers there are is
// the room's to say (app/game/stats.py lists them); this app shows whatever
// the tally holds (tally.js) and keeps no number of its own.

import { figure } from '../../phone/kit.js';
import { drawStairs } from '../../phone/shapes/stairs.js';
import { LINE } from '../../shapes/colors.js';
import { clear } from '../../ui/dom.js';

const LOOK_SECONDS = 1;      // how often the numbers are read while the screen is in sight
const STEPS = ['#eaf8dc', '#7fbf73', '#3f8a5c'];

// The app's sign: stairs that climb for ever.
function sign(ctx, { x, y, size }) {
  drawStairs(ctx, { x: x - size * 0.11, y: y + size * 0.14, size: size * 1.22, colors: STEPS, line: LINE,
    lineWidth: 1, flights: [4, 3, 2, 1], skirt: 2.4 });
}

// The app (phone/phone.js says what one is). tally: the page's (tally.js).
export function stats(tally) {
  return {
    id: 'stats',
    name: 'Stats',
    sign,
    screens: {
      '': {
        build(view) {
          let timer = null;
          let figures = new Map();     // a stat's id -> its figure on the screen
          const draw = () => {
            const listed = tally.stats();
            if (listed.length !== figures.size || listed.some((stat) => !figures.has(stat.id))) {
              clear(view.body);
              figures = new Map(listed.map((stat) => [stat.id, figure(stat.label)]));
              view.body.append(...[...figures.values()].map((one) => one.node));
            }
            for (const stat of listed) figures.get(stat.id).set(stat.value);
          };
          return {
            show() {
              draw();
              tally.level().then(draw);
              timer = setInterval(draw, LOOK_SECONDS * 1000);
            },
            hide() {
              clearInterval(timer);
            },
          };
        },
      },
    },
  };
}
