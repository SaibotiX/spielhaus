// rooms/world/www/characters/opponents/shiori/sprite.js — Shiori: two books
// lying on each other (reversible cubes, a closed one under an open one's
// pale pages), a cube head with two eyes hovering above them, and a small
// impossible triangle hanging beside it as a bookmark's tassel. Eight frames:
// the head hovers, the tassel sways, and the eyes blink once.

import { LINE, drawShadow } from '../../../shapes/colors.js';
import { drawCube } from '../../../shapes/cube.js';
import { drawTribar } from '../../../shapes/tribar.js';
import options from './options.js';

const MIDDLE = 0.8;

export default {
  kind: 'actor',
  options,
  size: [1.6, 2.4],
  foot: [MIDDLE, 2.24],
  frames: 8,
  draw(ctx, { frame, frames }) {
    const turn = (frame / frames) * Math.PI * 2;
    const hover = Math.sin(turn) * 0.045;
    drawShadow(ctx, MIDDLE, 2.24, 1.1);
    drawCube(ctx, { cx: MIDDLE, cy: 1.8, a: 0.5, b: 0.21, colors: options.body, line: LINE, lineWidth: 0.03 });
    drawCube(ctx, { cx: MIDDLE, cy: 1.3, a: 0.42, b: 0.17, colors: options.pages, line: LINE, lineWidth: 0.03 });
    const headY = 0.66 + hover;
    // the tassel hangs from the head's right corner and sways against the hover
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.022;
    ctx.beginPath();
    ctx.moveTo(MIDDLE + 0.33, headY - 0.1);
    ctx.lineTo(MIDDLE + 0.5, headY + 0.12 - hover);
    ctx.stroke();
    drawTribar(ctx, { x: MIDDLE + 0.37, y: headY + 0.1 - hover, size: 0.27, colors: options.ribbon, line: LINE, lineWidth: 0.018, beams: 4 });
    drawCube(ctx, { cx: MIDDLE, cy: headY, a: 0.34, b: 0.16, colors: options.head, line: LINE, lineWidth: 0.03 });
    // two eyes on the two lower faces; shut in frame 5
    ctx.fillStyle = options.eye;
    for (const side of [-1, 1]) {
      ctx.beginPath();
      if (frame === 5) ctx.ellipse(MIDDLE + side * 0.15, headY + 0.13, 0.05, 0.012, 0, 0, Math.PI * 2);
      else ctx.arc(MIDDLE + side * 0.15, headY + 0.13, 0.045, 0, Math.PI * 2);
      ctx.fill();
    }
  },
};
