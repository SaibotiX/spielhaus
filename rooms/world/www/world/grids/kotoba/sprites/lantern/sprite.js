// rooms/world/www/world/grids/kotoba/sprites/lantern/sprite.js — a stone
// lantern of the grove of words: three cubes on top of each other, the
// middle one lit, under a cap that is an impossible triangle.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const STONE = ['#dfe3ea', '#b4bac7', '#8d93a3'];

export default {
  kind: 'thing',
  size: [0.9, 1.7],
  foot: [0.45, 1.6],
  blocks: [{ x: 0, width: 0.5, depth: 0.4 }],
  draw(ctx) {
    drawShadow(ctx, 0.45, 1.6, 0.7);
    drawCube(ctx, { cx: 0.45, cy: 1.38, a: 0.26, b: 0.1, colors: STONE, line: LINE, lineWidth: 0.024 });
    ctx.fillStyle = STONE[1];
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.024;
    ctx.beginPath();
    ctx.rect(0.37, 0.86, 0.16, 0.44);
    ctx.fill();
    ctx.stroke();
    drawCube(ctx, { cx: 0.45, cy: 0.72, a: 0.24, b: 0.1, colors: ['#fff6c9', '#ffe08a', '#ffc94d'], line: LINE, lineWidth: 0.024 });
    drawTribar(ctx, { x: 0.17, y: 0.1, size: 0.56, colors: STONE, line: LINE, lineWidth: 0.022, beams: 4 });
  },
};
