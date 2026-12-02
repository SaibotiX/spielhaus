// rooms/world/www/world/grids/house/sprites/rug/sprite.js — the rug on the
// house's floor: one cloth across all its tiles, with an impossible triangle
// woven into every tile.

import { tracePatch } from '../../../../../shapes/patch.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { same }) {
    tracePatch(ctx, same, { margin: 0.1 });
    ctx.fillStyle = '#c8553d';
    ctx.fill();
    ctx.strokeStyle = '#f2d9a0';
    ctx.lineWidth = 0.05;
    ctx.stroke();
    drawTribar(ctx, { x: 0.27, y: 0.3, size: 0.46, colors: ['#f2d9a0', '#e3a86a', '#a8402f'] });
  },
};
