// rooms/world/www/world/grids/oasis/sprites/grass/sprite.js — the oasis'
// meadow: soft green tumbling blocks, and here and there a clover that is a
// tiny impossible triangle or a flower that is a tiny cube.

import { drawBlocks, drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const FLOWERS = [['#ffffff', '#ffe9a8', '#ffd166'], ['#ffd9ec', '#ffb3d1', '#f283b1']];

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { chance }) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#a9dc8f', '#9fd486', '#95cb7d'] });
    const luck = chance();
    const x = 0.15 + chance() * 0.6;
    const y = 0.15 + chance() * 0.6;
    if (luck < 0.16) {
      drawTribar(ctx, { x, y, size: 0.2, colors: ['#6fbf6a', '#58a85c', '#43904f'], beams: 4 });
    } else if (luck < 0.24) {
      drawCube(ctx, { cx: x, cy: y, a: 0.055, b: 0.028, colors: FLOWERS[luck < 0.2 ? 0 : 1] });
    }
  },
};
