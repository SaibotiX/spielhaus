// rooms/world/www/plans/plot/crops/sunfruit/sprite.js — the sunfruit as it
// grows: a seed in a mound of earth, a sprout, a plant with a green cube,
// and the ripe plant with its glowing cube. Four frames, one for each; the
// second variant is the same plant while it is thirsty: its leaves pale,
// a drop of water above it.

import { LINE, alpha } from '../../../../shapes/colors.js';
import { drawBlivet } from '../../../../shapes/blivet.js';
import { drawCube } from '../../../../shapes/cube.js';
import { drawTribar } from '../../../../shapes/tribar.js';
import options from './options.js';

const MIDDLE = 0.5;
const GROUND = 1.2;

function drop(ctx, x, y) {
  ctx.fillStyle = options.drop;
  ctx.strokeStyle = LINE;
  ctx.lineWidth = 0.02;
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(x, y - 0.13);
  ctx.quadraticCurveTo(x + 0.1, y + 0.02, x, y + 0.07);
  ctx.quadraticCurveTo(x - 0.1, y + 0.02, x, y - 0.13);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
}

// The stalk up to `top`, with a leaf to each side at the heights of `at`.
function plant(ctx, top, at, leaves) {
  drawBlivet(ctx, { x: MIDDLE - 0.05, y: top, width: 0.1, height: GROUND - top, colors: options.stalk, line: LINE, lineWidth: 0.014 });
  for (const [height, size] of at) {
    drawTribar(ctx, { x: MIDDLE - 0.04 - size, y: height, size, colors: leaves, line: LINE, lineWidth: 0.014, beams: 4 });
    drawTribar(ctx, { x: MIDDLE + 0.04, y: height + 0.04, size, colors: leaves, line: LINE, lineWidth: 0.014, beams: 4 });
  }
}

export default {
  kind: 'thing',
  options,
  size: [1.0, 1.32],
  foot: [MIDDLE, GROUND],
  frames: 4,
  variants: 2,
  draw(ctx, { frame, variant }) {
    const thirsty = variant === 1;
    const leaves = thirsty ? options.dry : options.leaf;
    // the mound it stands in
    drawCube(ctx, { cx: MIDDLE, cy: GROUND - 0.05, a: 0.2, b: 0.045, colors: options.earth, line: LINE, lineWidth: 0.016 });
    let top = GROUND - 0.12;         // where the drop hovers above
    if (frame === 0) {
      drawCube(ctx, { cx: MIDDLE, cy: GROUND - 0.15, a: 0.05, b: 0.025, colors: options.unripe, line: LINE, lineWidth: 0.012 });
    } else if (frame === 1) {
      top = 0.86;
      plant(ctx, top, [[0.84, 0.18]], leaves);
    } else {
      top = frame === 2 ? 0.6 : 0.46;
      plant(ctx, top + 0.12, [[top + 0.36, 0.24], [top + 0.14, 0.2]], leaves);
      if (frame === 3 && !thirsty) {
        const glow = ctx.createRadialGradient(MIDDLE, top, 0.02, MIDDLE, top, 0.42);
        glow.addColorStop(0, alpha(options.fruit[1], 0.55));
        glow.addColorStop(1, alpha(options.fruit[1], 0));
        ctx.fillStyle = glow;
        ctx.fillRect(MIDDLE - 0.45, top - 0.45, 0.9, 0.9);
      }
      const size = frame === 2 ? 0.11 : 0.19;
      drawCube(ctx, { cx: MIDDLE, cy: top, a: size, b: size * 0.48, colors: frame === 2 ? options.unripe : options.fruit,
        line: LINE, lineWidth: 0.02 });
    }
    if (thirsty) drop(ctx, MIDDLE + 0.24, top - 0.1);
  },
};
