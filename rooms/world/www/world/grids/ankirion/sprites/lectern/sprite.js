// rooms/world/www/world/grids/ankirion/sprites/lectern/sprite.js — the stand
// of the card garden's book: a stone foot, a post that is a devil's fork, and on
// top the book lying open, a ribbon between its pages. Old trees and the
// koi that were lost are read here (the grid makes this tile the pond's
// book).

import { drawBlivet } from '../../../../../shapes/blivet.js';
import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';

const MIDDLE = 0.6;
const GROUND = 1.5;
const STONE = ['#e6e1d4', '#bdb6a3', '#958e7b'];

export default {
  kind: 'thing',
  size: [1.2, 1.65],
  foot: [MIDDLE, GROUND],
  blocks: [{ x: 0, width: 0.62, depth: 0.42 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, GROUND, 0.85);
    drawCube(ctx, { cx: MIDDLE, cy: GROUND - 0.14, a: 0.3, b: 0.11, colors: STONE, line: LINE, lineWidth: 0.024 });
    drawBlivet(ctx, { x: MIDDLE - 0.13, y: 0.78, width: 0.26, height: 0.52, colors: ['#b79a7c', '#7d6248'], line: LINE,
      lineWidth: 0.02 });
    // the desk, tilted toward whoever reads
    drawCube(ctx, { cx: MIDDLE, cy: 0.62, a: 0.46, b: 0.17, colors: ['#d9b98a', '#a97c4b', '#8a6238'], line: LINE,
      lineWidth: 0.026 });
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.02;
    ctx.lineJoin = 'round';
    for (const [side, fill] of [[-1, '#ffffff'], [1, '#f6ecd2']]) {
      ctx.beginPath();
      ctx.moveTo(MIDDLE, 0.34);
      ctx.lineTo(MIDDLE + side * 0.34, 0.26);
      ctx.lineTo(MIDDLE + side * 0.34, 0.52);
      ctx.lineTo(MIDDLE, 0.6);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.stroke();
      ctx.save();
      ctx.strokeStyle = '#9aa3ad';
      ctx.lineWidth = 0.013;
      for (const row of [0.07, 0.13, 0.19]) {
        ctx.beginPath();
        ctx.moveTo(MIDDLE + side * 0.05, 0.34 + row - 0.01);
        ctx.lineTo(MIDDLE + side * 0.28, 0.34 + row - 0.064);
        ctx.stroke();
      }
      ctx.restore();
    }
    // the ribbon, in the colour of a koi's red
    ctx.fillStyle = '#ea4a30';
    ctx.beginPath();
    ctx.moveTo(MIDDLE - 0.035, 0.34);
    ctx.lineTo(MIDDLE + 0.035, 0.34);
    ctx.lineTo(MIDDLE + 0.035, 0.74);
    ctx.lineTo(MIDDLE, 0.69);
    ctx.lineTo(MIDDLE - 0.035, 0.74);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  },
};
