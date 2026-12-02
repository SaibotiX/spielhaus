// rooms/world/www/plans/pond/water/sprite.js — the water of a pond: deep and
// still, in a rim of pale stones that are small cubes, with a ripple here
// and a lily pad there, both impossible triangles. It belongs to the plan
// "pond" and to no grid: a grid lays it on the tiles it makes a pond of,
// over whatever floor it has, so every pond of the world looks like one.

import { drawCube } from '../../../shapes/cube.js';
import { tracePatch } from '../../../shapes/patch.js';
import { drawTribar, tribar } from '../../../shapes/tribar.js';

const STONE = ['#f1ede2', '#cfc8b6', '#aaa390'];
const PAD = ['#8fd27c', '#62b25e', '#3f8a4b'];
const SIDES = { n: [0.5, 0.06, 1, 0], e: [0.94, 0.5, 0, 1], s: [0.5, 0.94, 1, 0], w: [0.06, 0.5, 0, 1] };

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
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.22)';
  ctx.lineWidth = 0.016;
  ctx.lineJoin = 'round';
  ctx.stroke();
}

export default {
  kind: 'ground',
  walk: false,
  draw(ctx, { same, chance }) {
    tracePatch(ctx, same, { margin: 0.05 });
    ctx.fillStyle = '#b9b29c';
    ctx.fill();
    tracePatch(ctx, same, { margin: 0.13 });
    ctx.fillStyle = '#2f7f9c';
    ctx.fill();
    ctx.strokeStyle = '#6fb6cc';
    ctx.lineWidth = 0.03;
    ctx.stroke();
    // the depth: darker toward the middle of the tile, so the pond is no flat sheet
    const deep = ctx.createRadialGradient(0.5, 0.5, 0.1, 0.5, 0.5, 0.75);
    deep.addColorStop(0, 'rgba(18, 60, 84, 0.3)');
    deep.addColorStop(1, 'rgba(18, 60, 84, 0)');
    ctx.save();
    tracePatch(ctx, same, { margin: 0.15 });
    ctx.clip();
    ctx.fillStyle = deep;
    ctx.fillRect(0, 0, 1, 1);
    ctx.restore();
    // stones along every shore of the tile
    for (const [side, [x, y, alongX, alongY]] of Object.entries(SIDES)) {
      if (same[side]) continue;
      for (const at of [-0.3, -0.1, 0.1, 0.3]) {
        const size = 0.04 + chance() * 0.022;
        drawCube(ctx, { cx: x + alongX * (at + (chance() - 0.5) * 0.06), cy: y + alongY * (at + (chance() - 0.5) * 0.06),
          a: size, b: size * 0.5, colors: STONE, line: 'rgba(34, 49, 60, 0.45)', lineWidth: 0.008 });
      }
    }
    const luck = chance();
    const open = same.n && same.e && same.s && same.w;
    if (luck < 0.3) ripple(ctx, 0.2 + chance() * 0.35, 0.25 + chance() * 0.35, 0.2 + chance() * 0.14);
    else if (luck < 0.36 && !open) {
      // a lily pad, near a shore: the open water is the koi's
      drawTribar(ctx, { x: 0.3 + chance() * 0.25, y: 0.3 + chance() * 0.25, size: 0.2, colors: PAD,
        line: 'rgba(34, 49, 60, 0.5)', lineWidth: 0.01, beams: 4 });
    }
  },
};
