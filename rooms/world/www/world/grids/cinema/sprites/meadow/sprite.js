// rooms/world/www/world/grids/cinema/sprites/meadow/sprite.js — the floor of
// the open-air cinema: an evening meadow in deep, cool tumbling blocks, so
// that a lit screen stands out against it, with now and then a pale flower
// (a tiny cube) or a tuft that is a tiny impossible triangle.

import { drawBlocks, drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { chance }) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#6fae8e', '#65a384', '#5b987a'] });
    const luck = chance();
    const x = 0.15 + chance() * 0.6;
    const y = 0.15 + chance() * 0.6;
    if (luck < 0.14) {
      drawTribar(ctx, { x, y, size: 0.19, colors: ['#4f9474', '#3f8263', '#306f53'], beams: 4 });
    } else if (luck < 0.2) {
      drawCube(ctx, { cx: x, cy: y, a: 0.05, b: 0.026, colors: ['#fff6c9', '#ffe08a', '#ffc94d'] });
    }
  },
};
