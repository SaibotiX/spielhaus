// rooms/world/www/world/grids/dokusho/sprites/desk/sprite.js — the reading
// desk of the glade: a broad wooden cube with a large book lying open on it,
// a ribbon across one page.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';

const MIDDLE = 0.9;

export default {
  kind: 'thing',
  size: [1.8, 1.75],
  foot: [MIDDLE, 1.62],
  blocks: [{ x: 0, width: 1.3, depth: 0.8 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, 1.6, 1.5);
    drawCube(ctx, { cx: MIDDLE, cy: 0.98, a: 0.74, b: 0.31, colors: ['#e2c08f', '#b98a52', '#94683a'], line: LINE, lineWidth: 0.034 });
    // the open book on the top face: two pages that fall away from the spine
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.022;
    ctx.lineJoin = 'round';
    for (const [side, fill] of [[-1, '#ffffff'], [1, '#f6ecd2']]) {
      ctx.beginPath();
      ctx.moveTo(MIDDLE, 0.5);
      ctx.lineTo(MIDDLE + side * 0.36, 0.42);
      ctx.lineTo(MIDDLE + side * 0.36, 0.7);
      ctx.lineTo(MIDDLE, 0.78);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.stroke();
      // three lines of writing on each page
      ctx.save();
      ctx.strokeStyle = '#9aa3ad';
      ctx.lineWidth = 0.014;
      for (const row of [0.08, 0.14, 0.2]) {
        ctx.beginPath();
        ctx.moveTo(MIDDLE + side * 0.06, 0.5 + row - 0.012);
        ctx.lineTo(MIDDLE + side * 0.3, 0.5 + row - 0.066);
        ctx.stroke();
      }
      ctx.restore();
    }
    // the ribbon that keeps the place
    ctx.fillStyle = '#f0654a';
    ctx.beginPath();
    ctx.moveTo(MIDDLE + 0.2, 0.455);
    ctx.lineTo(MIDDLE + 0.27, 0.44);
    ctx.lineTo(MIDDLE + 0.27, 0.86);
    ctx.lineTo(MIDDLE + 0.235, 0.82);
    ctx.lineTo(MIDDLE + 0.2, 0.875);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  },
};
