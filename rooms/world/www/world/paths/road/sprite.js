// rooms/world/www/world/paths/road/sprite.js — the rough dirt road that leads
// from one place of the world to the next: trodden earth with a ragged edge,
// and pebbles that are tiny cubes. It belongs to no grid: every grid and
// every trail lays it under the same name, so the road runs across their
// edges without a seam.

import { drawCube } from '../../../shapes/cube.js';
import { tracePatch } from '../../../shapes/patch.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { same, chance }) {
    tracePatch(ctx, same, { margin: 0.13, rough: 0.7, chance });
    ctx.fillStyle = '#d9b98a';
    ctx.fill();
    ctx.strokeStyle = '#b89464';
    ctx.lineWidth = 0.04;
    ctx.stroke();
    const pebbles = 1 + Math.floor(chance() * 3);
    for (let count = 0; count < pebbles; count += 1) {
      drawCube(ctx, { cx: 0.25 + chance() * 0.5, cy: 0.25 + chance() * 0.5, a: 0.045 + chance() * 0.03, b: 0.022,
        colors: ['#efdcb8', '#c7a274', '#a8804f'] });
    }
  },
};
