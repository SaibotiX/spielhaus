// rooms/world/www/world/forest/tree/sprite.js — a tree of the forest that
// fills everything between the grids: a crown that is an impossible triangle on
// a trunk that is a devil's fork. Three kinds, picked by the place: a broad
// one, one with a second crown, and a pale one.
//
// A tree is kept low: its crown reaches only half a tile over the tile
// behind it. The forest lines every path, and a taller tree to the south of
// a path would hide the path and whoever walks on it.

import { LINE, drawShadow } from '../../../shapes/colors.js';
import { drawBlivet } from '../../../shapes/blivet.js';
import { drawTribar } from '../../../shapes/tribar.js';

const MIDDLE = 0.75;
const TRUNK = ['#9a7350', '#6b4a33'];
const CROWNS = [
  ['#4fa46a', '#2f7d51', '#1f5a3c'],
  ['#5fb074', '#37895a', '#235f41'],
  ['#7dbb78', '#4f9a62', '#2f7048'],
];

function crown(ctx, colors, size, top) {
  drawTribar(ctx, { x: MIDDLE - size / 2, y: top, size, colors, line: LINE, lineWidth: 0.03 });
}

export default {
  kind: 'thing',
  size: [1.5, 1.7],
  foot: [MIDDLE, 1.6],
  variants: 3,
  draw(ctx, { variant }) {
    drawShadow(ctx, MIDDLE, 1.6, 0.8);
    drawBlivet(ctx, { x: MIDDLE - 0.15, y: 1.12, width: 0.3, height: 0.5, colors: TRUNK, line: LINE, lineWidth: 0.022 });
    const colors = CROWNS[variant];
    if (variant === 1) {
      crown(ctx, colors, 1.12, 0.3);
      crown(ctx, colors, 0.78, 0.03);
    } else {
      crown(ctx, colors, variant === 0 ? 1.24 : 1.08, variant === 0 ? 0.14 : 0.28);
    }
  },
};
