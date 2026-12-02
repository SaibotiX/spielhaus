// rooms/world/www/world/grids/house/sprites/wall/sprite.js — the house's
// walls, seen from above and a little from the south: the top of the wall,
// and below it the wall's face wherever no further wall follows to the south.

import { drawBlocks } from '../../../../../shapes/cube.js';

export default {
  kind: 'ground',
  walk: false,
  draw(ctx, { same }) {
    ctx.fillStyle = '#4a3d5c';
    ctx.fillRect(0, 0, 1, 1);
    if (same.s) return;
    // the face: plum tumbling blocks under a pale rail
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0.36, 1, 0.64);
    ctx.clip();
    drawBlocks(ctx, { width: 1, height: 1, across: 3, rows: 2, colors: ['#8a759c', '#6f5d84', '#5a4a6e'] });
    ctx.restore();
    ctx.fillStyle = '#e9dcc3';
    ctx.fillRect(0, 0.3, 1, 0.08);
    ctx.fillStyle = 'rgba(20, 16, 30, 0.35)';
    ctx.fillRect(0, 0.93, 1, 0.07);
  },
};
