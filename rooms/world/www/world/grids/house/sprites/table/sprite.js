// rooms/world/www/world/grids/house/sprites/table/sprite.js — the table in
// the house: a wooden cube with the player's book lying open on it.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';

export default {
  kind: 'thing',
  size: [1.2, 1.35],
  foot: [0.6, 1.25],
  blocks: [{ x: 0, width: 0.9, depth: 0.7 }],
  draw(ctx) {
    drawShadow(ctx, 0.6, 1.24, 1.0);
    drawCube(ctx, { cx: 0.6, cy: 0.7, a: 0.5, b: 0.25, colors: ['#e2c08f', '#b98a52', '#94683a'], line: LINE, lineWidth: 0.028 });
    // the open book on the top face
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.018;
    for (const [side, fill] of [[-1, '#ffffff'], [1, '#f1ead8']]) {
      ctx.beginPath();
      ctx.moveTo(0.6, 0.38);
      ctx.lineTo(0.6 + side * 0.2, 0.33);
      ctx.lineTo(0.6 + side * 0.2, 0.5);
      ctx.lineTo(0.6, 0.55);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.stroke();
    }
  },
};
