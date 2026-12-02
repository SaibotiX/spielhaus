// rooms/world/www/characters/wildlife/cubeling/sprite.js — the cubeling: a
// reversible cube with two ears that hops across the meadow. Eight frames of
// one hop; in frame 0 it sits.

import { LINE, drawShadow } from '../../../shapes/colors.js';
import { drawCube } from '../../../shapes/cube.js';
import options from './options.js';

const MIDDLE = 0.4;

function ear(ctx, x, y, tilt) {
  ctx.beginPath();
  ctx.moveTo(x - 0.05, y);
  ctx.lineTo(x + tilt, y - 0.17);
  ctx.lineTo(x + 0.05, y);
  ctx.closePath();
  ctx.fillStyle = options.ear;
  ctx.fill();
  ctx.strokeStyle = LINE;
  ctx.lineWidth = 0.02;
  ctx.lineJoin = 'round';
  ctx.stroke();
}

export default {
  kind: 'actor',
  options,
  size: [0.8, 0.95],
  foot: [MIDDLE, 0.84],
  frames: 8,
  draw(ctx, { frame, frames }) {
    const height = Math.sin((frame / frames) * Math.PI) * 0.2;    // one arc per hop
    drawShadow(ctx, MIDDLE, 0.84, 0.42 - height * 0.6);
    const y = 0.62 - height;
    ear(ctx, MIDDLE - 0.11, y - 0.16, -0.04);
    ear(ctx, MIDDLE + 0.11, y - 0.16, 0.04);
    drawCube(ctx, { cx: MIDDLE, cy: y, a: 0.21, b: 0.1, colors: options.body, line: LINE, lineWidth: 0.022 });
    ctx.fillStyle = options.eye;
    for (const dx of [-0.09, 0.09]) {
      ctx.beginPath();
      ctx.arc(MIDDLE + dx, y + 0.07, 0.026, 0, Math.PI * 2);
      ctx.fill();
    }
  },
};
