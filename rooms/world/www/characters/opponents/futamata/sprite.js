// rooms/world/www/characters/opponents/futamata/sprite.js — Futamata: a
// devil's fork that stands on three legs under two shoulders, a cube head
// with one eye floating above, and a small impossible triangle as its crown.
// Eight frames: the head hovers and the eye blinks once.

import { LINE, drawShadow } from '../../../shapes/colors.js';
import { drawBlivet } from '../../../shapes/blivet.js';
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
    const hover = Math.sin((frame / frames) * Math.PI * 2) * 0.045;
    drawShadow(ctx, MIDDLE, 2.24, 1.05);
    drawBlivet(ctx, { x: MIDDLE - 0.45, y: 1.02, width: 0.9, height: 1.24, colors: options.body, line: LINE, lineWidth: 0.03 });
    // the bar across the two shoulders
    ctx.fillStyle = options.body[0];
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.03;
    ctx.beginPath();
    ctx.rect(MIDDLE - 0.54, 0.9, 1.08, 0.14);
    ctx.fill();
    ctx.stroke();
    const headY = 0.52 + hover;
    drawCube(ctx, { cx: MIDDLE, cy: headY, a: 0.34, b: 0.16, colors: options.head, line: LINE, lineWidth: 0.03 });
    // one eye, where the two lower faces meet; it is shut in frame 5
    const open = frame === 5 ? 0.015 : 0.085;
    ctx.fillStyle = options.eye;
    ctx.beginPath();
    ctx.ellipse(MIDDLE, headY + 0.13, 0.1, open, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    if (frame !== 5) {
      ctx.fillStyle = options.pupil;
      ctx.beginPath();
      ctx.arc(MIDDLE, headY + 0.14, 0.04, 0, Math.PI * 2);
      ctx.fill();
    }
    drawTribar(ctx, { x: MIDDLE - 0.17, y: headY - 0.56, size: 0.34, colors: options.crown, line: LINE, lineWidth: 0.02, beams: 4 });
  },
};
