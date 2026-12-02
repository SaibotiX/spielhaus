// rooms/world/www/world/grids/dokusho/sprites/stack/sprite.js — a pile of
// books left in the moss: three reversible cubes on top of each other, each
// a little askew, with an impossible triangle lying on the topmost as a
// paperweight.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const MIDDLE = 0.5;
const BOOKS = [
  { dx: 0.0, cy: 0.98, a: 0.36, colors: ['#8fb7e8', '#4f7fc2', '#34588f'] },
  { dx: 0.04, cy: 0.74, a: 0.32, colors: ['#f6d58a', '#e0a93f', '#b07f24'] },
  { dx: -0.03, cy: 0.52, a: 0.28, colors: ['#f2a39a', '#d9605a', '#a23c3c'] },
];

export default {
  kind: 'thing',
  size: [1.0, 1.3],
  foot: [MIDDLE, 1.2],
  blocks: [{ x: 0, width: 0.6, depth: 0.45 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, 1.19, 0.8);
    for (const book of BOOKS) {
      drawCube(ctx, { cx: MIDDLE + book.dx, cy: book.cy, a: book.a, b: 0.09, colors: book.colors, line: LINE, lineWidth: 0.024 });
    }
    drawTribar(ctx, { x: MIDDLE - 0.14, y: 0.2, size: 0.24, colors: ['#dfe3ea', '#b4bac7', '#8d93a3'], line: LINE, lineWidth: 0.016, beams: 4 });
  },
};
