// rooms/world/www/characters/player/sprite.js — the player's character: a
// cloak that is an impossible triangle, under a head that is a reversible cube,
// on two small cube shoes. Eight frames of one stride for each of the four
// facings; frame 0 is also how it stands.

import { LINE, drawShadow } from '../../shapes/colors.js';
import { drawCube } from '../../shapes/cube.js';
import { drawTribar } from '../../shapes/tribar.js';
import options from './options.js';

const MIDDLE = 0.6;

// Where the two shoes are in a stride: seen from the front or back they
// move toward and away from the viewer, seen from the side back and forth.
function shoes(ctx, facing, swing) {
  const lift = (amount) => Math.max(0, amount) * 0.06;
  const side = facing === 1 || facing === 2;
  const feet = side
    ? [[MIDDLE + swing * 0.15, 1.46 - lift(swing)], [MIDDLE - swing * 0.15, 1.46 - lift(-swing)]]
    : [[MIDDLE - 0.16, 1.46 + swing * 0.05 - lift(swing)], [MIDDLE + 0.16, 1.46 - swing * 0.05 - lift(-swing)]];
  for (const [x, y] of feet) {
    drawCube(ctx, { cx: x, cy: y, a: 0.115, b: 0.05, colors: options.shoes, line: LINE, lineWidth: 0.022 });
  }
}

function eyes(ctx, facing, x, y) {
  const spots = { 0: [-0.115, 0.115], 1: [-0.17], 2: [0.17] }[facing] || [];
  ctx.fillStyle = options.eye;
  for (const dx of spots) {
    ctx.beginPath();
    ctx.ellipse(x + dx, y + 0.09, 0.034, 0.05, 0, 0, Math.PI * 2);
    ctx.fill();
  }
}

export default {
  kind: 'actor',
  options,
  size: [1.2, 1.7],
  foot: [MIDDLE, 1.52],
  frames: 8,
  facings: 4,
  draw(ctx, { facing, frame, frames }) {
    const turn = (frame / frames) * Math.PI * 2;
    const swing = Math.sin(turn);
    const bob = Math.abs(swing) * 0.035;
    const lean = { 1: -0.03, 2: 0.03 }[facing] || 0;
    drawShadow(ctx, MIDDLE, 1.52, 0.62);
    shoes(ctx, facing, swing);
    drawTribar(ctx, { x: MIDDLE - 0.41, y: 0.66 - bob, size: 0.82, colors: options.cloak, line: LINE, lineWidth: 0.026 });
    const headY = 0.44 - bob;
    drawCube(ctx, { cx: MIDDLE + lean, cy: headY, a: 0.27, b: 0.125, colors: options.head, line: LINE, lineWidth: 0.026 });
    eyes(ctx, facing, MIDDLE + lean, headY);
  },
};
