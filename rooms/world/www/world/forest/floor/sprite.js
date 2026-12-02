// rooms/world/www/world/forest/floor/sprite.js — the forest's floor: what lies
// under the trees everywhere that is no grid. Dark tumbling blocks, so that
// even the shade between two trunks is an impossible pavement.

import { drawBlocks } from '../../../shapes/cube.js';

export default {
  kind: 'ground',
  walk: false,
  draw(ctx) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#24523e', '#1f4737', '#1a3d30'] });
  },
};
