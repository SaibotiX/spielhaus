// rooms/world/www/world/paths/verge/sprite.js — the floor of a trail: the strip
// of forest that has been walked clear between two places. Mossy tumbling
// blocks, lighter than the forest's shade and darker than any meadow, with a
// fallen leaf here and there that is a tiny impossible triangle. The road lies
// on top of it along the trail's middle.

import { drawBlocks } from '../../../shapes/cube.js';
import { drawTribar } from '../../../shapes/tribar.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { chance }) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#7fb57a', '#72a970', '#669d66'] });
    if (chance() < 0.14) {
      drawTribar(ctx, { x: 0.15 + chance() * 0.6, y: 0.15 + chance() * 0.6, size: 0.17,
        colors: ['#e3b45c', '#c98f3d', '#a8702c'], beams: 4 });
    }
  },
};
