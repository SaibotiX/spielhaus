// rooms/world/www/plans/plot/soil/sprite.js — the earth of a planting tile: a
// dark, dug-over patch with furrows, lying on whatever floor the place has.
// It belongs to the plan "plot" and to no grid: a grid lays it on the tiles
// it makes plots of, so every bed of the world looks like one.

import { tracePatch } from '../../../shapes/patch.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { same }) {
    tracePatch(ctx, same, { margin: 0.09 });
    ctx.fillStyle = '#8a5f3d';
    ctx.fill();
    ctx.strokeStyle = '#6b472c';
    ctx.lineWidth = 0.045;
    ctx.stroke();
    // three furrows across the tile
    ctx.strokeStyle = '#74502f';
    ctx.lineWidth = 0.05;
    ctx.lineCap = 'round';
    for (const row of [0.3, 0.52, 0.74]) {
      ctx.beginPath();
      ctx.moveTo(same.w ? 0 : 0.2, row);
      ctx.lineTo(same.e ? 1 : 0.8, row);
      ctx.stroke();
    }
  },
};
