// rooms/world/www/world/grids/oasis/sprites/cottage/sprite.js — the player's
// house, seen from outside: a reversible cube for its walls under a roof that
// is an impossible triangle, a door in the left wall, a lit window in the right.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const MIDDLE = 1.7;

// A patch on the left (-1) or right (1) wall: the walls slant, so a door or
// window is a parallelogram that slants with them.
function onWall(ctx, side, { along, up, width, height, fill }) {
  const slant = 0.4;                      // the walls' fall per tile across
  const x0 = MIDDLE + side * along;
  const x1 = MIDDLE + side * (along + width);
  const base = (x) => 3.45 - Math.abs(x - MIDDLE) * slant;
  ctx.beginPath();
  ctx.moveTo(x0, base(x0) - up);
  ctx.lineTo(x1, base(x1) - up);
  ctx.lineTo(x1, base(x1) - up - height);
  ctx.lineTo(x0, base(x0) - up - height);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.strokeStyle = LINE;
  ctx.lineWidth = 0.03;
  ctx.lineJoin = 'round';
  ctx.stroke();
}

export default {
  kind: 'thing',
  size: [3.4, 3.7],
  foot: [MIDDLE, 3.5],
  blocks: [{ x: 0, width: 2.5, depth: 1.25 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, 3.4, 3.0);
    drawCube(ctx, { cx: MIDDLE, cy: 2.45, a: 1.25, b: 0.5, colors: ['#f6e7c8', '#ead2a4', '#cfae7c'], line: LINE, lineWidth: 0.04 });
    onWall(ctx, -1, { along: 0.5, up: 0.02, width: 0.44, height: 0.7, fill: '#8a5f3c' });
    onWall(ctx, 1, { along: 0.42, up: 0.3, width: 0.5, height: 0.4, fill: '#ffe9a8' });
    ctx.fillStyle = '#ffd166';
    ctx.beginPath();
    ctx.arc(MIDDLE - 0.6, 2.9, 0.035, 0, Math.PI * 2);
    ctx.fill();
    // the roof ends above the door's lintel, so the walls show below it
    drawTribar(ctx, { x: MIDDLE - 1.25, y: 0.08, size: 2.5, colors: ['#e8694d', '#c44a35', '#93352b'], line: LINE, lineWidth: 0.045 });
  },
};
