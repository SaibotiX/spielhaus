// rooms/world/www/world/grids/ankirion/sprites/frame/sprite.js — the shape
// through which the cards are done in the card garden: a standing frame in the
// measure of a card, four beams that each lie over the next (an impossible
// polygon), on a stone foot, with a pale card glowing in it. Whoever steps
// up to it does their cards (the grid makes this tile the place's cards).

import { LINE, alpha, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawPolybar, polybar, trace } from '../../../../../shapes/polybar.js';

const MIDDLE = 0.85;
const GROUND = 2.2;
const BEAMS = ['#cfe6ff', '#78b6f0', '#3a82cf'];
const STONE = ['#e6e1d4', '#bdb6a3', '#958e7b'];
const BOX = { left: 0.2, right: 1.5, top: 0.12, bottom: 1.86 };

export default {
  kind: 'thing',
  size: [1.7, 2.35],
  foot: [MIDDLE, GROUND],
  blocks: [{ x: 0, width: 1.0, depth: 0.4 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, GROUND, 1.5);
    drawCube(ctx, { cx: MIDDLE, cy: GROUND - 0.17, a: 0.62, b: 0.13, colors: STONE, line: LINE, lineWidth: 0.026 });
    const shape = polybar([[BOX.left, BOX.top], [BOX.right, BOX.top], [BOX.right, BOX.bottom], [BOX.left, BOX.bottom]], 0.27);
    // what shows in it: a card, lit from within
    const glow = ctx.createLinearGradient(0, BOX.top, 0, BOX.bottom);
    glow.addColorStop(0, '#fffdf3');
    glow.addColorStop(1, '#ffe9b0');
    trace(ctx, shape.hole);
    ctx.fillStyle = glow;
    ctx.fill();
    ctx.strokeStyle = alpha(LINE, 0.35);
    ctx.lineWidth = 0.03;
    ctx.lineCap = 'round';
    for (const [y, from, to] of [[0.72, 0.62, 1.08], [0.92, 0.6, 1.1], [1.12, 0.68, 1.02]]) {
      ctx.beginPath();
      ctx.moveTo(from, y);
      ctx.lineTo(to, y);
      ctx.stroke();
    }
    drawPolybar(ctx, { shape, colors: BEAMS, line: LINE, lineWidth: 0.03 });
  },
};
