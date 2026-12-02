// rooms/world/www/world/grids/house/sprites/bed/sprite.js — the bed the
// player wakes up in: a quilt of tumbling blocks and a pillow that is a cube.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawBlocks, drawCube } from '../../../../../shapes/cube.js';

export default {
  kind: 'thing',
  size: [1.3, 2.1],
  foot: [0.65, 2.0],
  blocks: [{ x: 0, width: 1.0, depth: 1.7 }],
  draw(ctx) {
    drawShadow(ctx, 0.65, 1.98, 1.2);
    ctx.lineWidth = 0.03;
    ctx.strokeStyle = LINE;
    ctx.fillStyle = '#8a5f3c';
    ctx.beginPath();
    ctx.roundRect(0.1, 0.12, 1.1, 1.86, 0.1);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#f6efe2';
    ctx.beginPath();
    ctx.roundRect(0.17, 0.24, 0.96, 1.66, 0.07);
    ctx.fill();
    // the quilt
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(0.17, 0.78, 0.96, 1.12, 0.07);
    ctx.clip();
    ctx.translate(0.17, 0.78);
    drawBlocks(ctx, { width: 0.96, height: 1.12, across: 3, rows: 2, colors: ['#9ad1d4', '#5fa8b5', '#3d7f93'] });
    ctx.restore();
    ctx.beginPath();
    ctx.roundRect(0.17, 0.78, 0.96, 1.12, 0.07);
    ctx.stroke();
    drawCube(ctx, { cx: 0.65, cy: 0.5, a: 0.3, b: 0.09, colors: ['#ffffff', '#e8e2f2', '#cfc6e0'], line: LINE, lineWidth: 0.022 });
  },
};
