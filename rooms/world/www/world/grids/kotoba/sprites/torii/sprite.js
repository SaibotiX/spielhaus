// rooms/world/www/world/grids/kotoba/sprites/torii/sprite.js — the gate of
// the grove of words: a torii whose two posts are devil's forks (square at
// the beams, three round feet in the ground), with an impossible triangle on its
// tablet. One walks through between the posts.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawBlivet } from '../../../../../shapes/blivet.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const MIDDLE = 2.2;
const RED = ['#f0654a', '#b83a2b'];
const POST = 1.3;      // from the middle to a post's middle

function beam(ctx, y, halfWidth, height, lift) {
  ctx.beginPath();
  ctx.moveTo(MIDDLE - halfWidth, y - lift);
  ctx.quadraticCurveTo(MIDDLE, y + lift * 0.6, MIDDLE + halfWidth, y - lift);
  ctx.lineTo(MIDDLE + halfWidth - 0.06, y + height - lift);
  ctx.quadraticCurveTo(MIDDLE, y + height + lift * 0.6, MIDDLE - halfWidth + 0.06, y + height - lift);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
}

export default {
  kind: 'thing',
  size: [4.4, 3.5],
  foot: [MIDDLE, 3.3],
  blocks: [{ x: -POST, width: 0.6, depth: 0.5 }, { x: POST, width: 0.6, depth: 0.5 }],
  draw(ctx) {
    for (const side of [-1, 1]) {
      drawShadow(ctx, MIDDLE + side * POST, 3.3, 0.9);
      drawBlivet(ctx, { x: MIDDLE + side * POST - 0.3, y: 1.0, width: 0.6, height: 2.32, colors: RED, line: LINE, lineWidth: 0.03 });
    }
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.035;
    ctx.lineJoin = 'round';
    ctx.fillStyle = RED[1];
    beam(ctx, 1.22, 1.75, 0.2, 0);
    ctx.fillStyle = '#2f3440';
    beam(ctx, 0.5, 2.15, 0.14, 0.12);
    ctx.fillStyle = RED[0];
    beam(ctx, 0.62, 2.05, 0.24, 0.12);
    // the tablet between the beams
    ctx.fillStyle = '#f6e7c8';
    ctx.beginPath();
    ctx.rect(MIDDLE - 0.24, 0.84, 0.48, 0.42);
    ctx.fill();
    ctx.stroke();
    drawTribar(ctx, { x: MIDDLE - 0.16, y: 0.9, size: 0.32, colors: ['#f0654a', '#b83a2b', '#7a261c'], beams: 4 });
  },
};
