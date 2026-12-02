// rooms/world/www/world/grids/cinema/sprites/projector/sprite.js — the
// projector of the open-air cinema, seen from behind as it looks up at the
// screen: a dark cube on a devil's fork for a tripod, two reels on top that
// are impossible triangles, and a small bright cube for its lens. The film is
// chosen here (the grid makes this tile the screen's control).

import { drawBlivet } from '../../../../../shapes/blivet.js';
import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const MIDDLE = 0.6;
const REEL = ['#dfe3ea', '#b4bac7', '#8d93a3'];

export default {
  kind: 'thing',
  size: [1.2, 1.9],
  foot: [MIDDLE, 1.78],
  blocks: [{ x: 0, width: 0.6, depth: 0.45 }],
  draw(ctx) {
    drawShadow(ctx, MIDDLE, 1.77, 0.8);
    drawBlivet(ctx, { x: MIDDLE - 0.2, y: 1.12, width: 0.4, height: 0.66, colors: ['#b79a7c', '#7d6248'], line: LINE, lineWidth: 0.022 });
    drawTribar(ctx, { x: MIDDLE - 0.44, y: 0.14, size: 0.42, colors: REEL, line: LINE, lineWidth: 0.018, beams: 4 });
    drawTribar(ctx, { x: MIDDLE + 0.02, y: 0.3, size: 0.42, colors: REEL, line: LINE, lineWidth: 0.018, beams: 4 });
    drawCube(ctx, { cx: MIDDLE, cy: 0.9, a: 0.38, b: 0.17, colors: ['#5d6b7e', '#3f4b5c', '#2c3644'], line: LINE, lineWidth: 0.028 });
    // the lens, toward the screen
    drawCube(ctx, { cx: MIDDLE, cy: 0.56, a: 0.11, b: 0.05, colors: ['#fff6c9', '#ffe08a', '#ffc94d'], line: LINE, lineWidth: 0.02 });
  },
};
