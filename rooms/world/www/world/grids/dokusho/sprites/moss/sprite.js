// rooms/world/www/world/grids/dokusho/sprites/moss/sprite.js — the reading
// glade's floor: cool, soft moss in tumbling blocks, quieter than the oasis'
// meadow, with now and then a leaf of paper that the wind took from a book
// (a tiny cube) or a sprig that is a tiny impossible triangle.

import { drawBlocks, drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { chance }) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#9bd8c0', '#8fceb5', '#83c3aa'] });
    const luck = chance();
    const x = 0.15 + chance() * 0.6;
    const y = 0.15 + chance() * 0.6;
    if (luck < 0.12) {
      drawTribar(ctx, { x, y, size: 0.19, colors: ['#5fb89c', '#4aa387', '#388c73'], beams: 4 });
    } else if (luck < 0.17) {
      drawCube(ctx, { cx: x, cy: y, a: 0.06, b: 0.03, colors: ['#ffffff', '#f6ecd2', '#e4d4ac'] });
    }
  },
};
