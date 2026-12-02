// rooms/world/www/world/grids/cinema/sprites/lamp/sprite.js — the lamp that
// lights the projector of the open-air cinema: a glass between a stone foot
// and a cap that is an impossible triangle. Six frames, from empty to full: the
// glow in the glass stands as high as the lamp has been fed (the grid makes
// this a container that takes sunfruit).

import { LINE, alpha, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const MIDDLE = 0.55;
const STONE = ['#dfe3ea', '#b4bac7', '#8d93a3'];
const GLOW = '#ffd966';
const GLASS = { left: MIDDLE - 0.2, top: 0.62, width: 0.4, height: 0.74 };

export default {
  kind: 'thing',
  size: [1.1, 1.9],
  foot: [MIDDLE, 1.78],
  frames: 6,
  blocks: [{ x: 0, width: 0.6, depth: 0.45 }],
  draw(ctx, { frame, frames }) {
    const full = frame / (frames - 1);
    drawShadow(ctx, MIDDLE, 1.77, 0.8);
    if (full > 0) {
      const halo = ctx.createRadialGradient(MIDDLE, 1.0, 0.05, MIDDLE, 1.0, 0.55);
      halo.addColorStop(0, alpha(GLOW, 0.35 * full));
      halo.addColorStop(1, alpha(GLOW, 0));
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0.4, 1.1, 1.2);
    }
    drawCube(ctx, { cx: MIDDLE, cy: 1.54, a: 0.3, b: 0.115, colors: STONE, line: LINE, lineWidth: 0.024 });
    // the glass, and the glow standing in it
    ctx.fillStyle = '#eef6fb';
    ctx.fillRect(GLASS.left, GLASS.top, GLASS.width, GLASS.height);
    ctx.fillStyle = GLOW;
    ctx.fillRect(GLASS.left, GLASS.top + GLASS.height * (1 - full), GLASS.width, GLASS.height * full);
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 0.024;
    ctx.lineJoin = 'round';
    ctx.strokeRect(GLASS.left, GLASS.top, GLASS.width, GLASS.height);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.55)';
    ctx.fillRect(GLASS.left + 0.05, GLASS.top + 0.06, 0.06, GLASS.height - 0.12);
    drawTribar(ctx, { x: MIDDLE - 0.33, y: 0.08, size: 0.66, colors: STONE, line: LINE, lineWidth: 0.022, beams: 4 });
  },
};
