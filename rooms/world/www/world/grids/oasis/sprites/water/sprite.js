// rooms/world/www/world/grids/oasis/sprites/water/sprite.js — the lake: clear
// water over a sandy shore, with ripples that are the outlines of impossible
// triangles.

import { tracePatch } from '../../../../../shapes/patch.js';
import { tribar } from '../../../../../shapes/tribar.js';

function ripple(ctx, x, y, size) {
  const shape = tribar(5);
  ctx.beginPath();
  for (const points of [shape.outline, shape.hole]) {
    points.forEach(([px, py], index) => {
      if (index === 0) ctx.moveTo(x + px * size, y + py * size);
      else ctx.lineTo(x + px * size, y + py * size);
    });
    ctx.closePath();
  }
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.4)';
  ctx.lineWidth = 0.018;
  ctx.lineJoin = 'round';
  ctx.stroke();
}

export default {
  kind: 'ground',
  walk: false,
  draw(ctx, { same, chance }) {
    tracePatch(ctx, same, { margin: 0.07 });
    ctx.fillStyle = '#ecd9a6';
    ctx.fill();
    tracePatch(ctx, same, { margin: 0.16 });
    ctx.fillStyle = '#58b6e0';
    ctx.fill();
    ctx.strokeStyle = '#8fd3f0';
    ctx.lineWidth = 0.035;
    ctx.stroke();
    if (chance() < 0.4) ripple(ctx, 0.2 + chance() * 0.35, 0.25 + chance() * 0.35, 0.22 + chance() * 0.14);
  },
};
