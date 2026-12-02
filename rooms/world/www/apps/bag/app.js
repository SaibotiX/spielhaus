// rooms/world/www/apps/bag/app.js — the phone's Bag: what the player carries
// from one feature of a place to another, each kind of thing with how many
// of it there are. The bag is the walk's (engine/bag.js: a harvest goes into
// it, a container is fed from it); this app shows it and keeps nothing of
// its own.

import { figure } from '../../phone/kit.js';
import { LINE } from '../../shapes/colors.js';
import { drawCube } from '../../shapes/cube.js';
import { clear, el } from '../../ui/dom.js';

const CLOTH = ['#f6e2b3', '#d2a560', '#a87a3c'];
const EMPTY = 'Your bag is empty. What you harvest in a place is carried in it to where that place needs it.';

// The app's sign: a sack that is a cube, under its strap.
function sign(ctx, { x, y, size }) {
  Object.assign(ctx, { strokeStyle: LINE, lineWidth: size * 0.07, lineCap: 'round' });
  ctx.beginPath();
  ctx.arc(x + size / 2, y + size * 0.36, size * 0.2, Math.PI, 0);
  ctx.stroke();
  drawCube(ctx, { cx: x + size / 2, cy: y + size * 0.62, a: size * 0.4, b: size * 0.17, colors: CLOTH, line: LINE, lineWidth: 1.6 });
}

// The app (phone/phone.js says what one is). bag: the player's (main.js
// makes it).
export function bagApp(bag) {
  return {
    id: 'bag',
    name: 'Bag',
    sign,
    screens: {
      '': {
        build(view) {
          let stop = () => {};
          const draw = () => {
            clear(view.body);
            const things = bag.things();
            if (things.length === 0) view.body.append(el('p', { class: 'wd-muted', text: EMPTY }));
            for (const { word, count } of things) {
              const one = figure(word.charAt(0).toUpperCase() + word.slice(1));
              one.set(count);
              view.body.append(one.node);
            }
          };
          return {
            // while it is in sight it follows the bag: a harvest shows at once
            show() {
              draw();
              stop = bag.watch(draw);
            },
            hide() {
              stop();
            },
          };
        },
      },
    },
  };
}
