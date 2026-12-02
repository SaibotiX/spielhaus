// rooms/world/www/world/grids/house/sprites/floor/sprite.js — the house's
// wooden floor: tumbling blocks, the parquet that is a pile of cubes or a
// honeycomb of corners, whichever the eye decides.

import { alpha } from '../../../../../shapes/colors.js';
import { drawBlocks } from '../../../../../shapes/cube.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#ecd3a8', '#d4ab74', '#b98a52'],
      line: alpha('#6b4a2c', 0.35), lineWidth: 0.012 });
  },
};
