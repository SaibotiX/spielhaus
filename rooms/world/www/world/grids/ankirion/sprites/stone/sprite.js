// rooms/world/www/world/grids/ankirion/sprites/stone/sprite.js — a garden
// stone of the card garden: three cubes leaning on each other, the largest with
// moss on its top.

import { LINE, drawShadow } from '../../../../../shapes/colors.js';
import { drawCube } from '../../../../../shapes/cube.js';

const STONE = ['#dcd6c8', '#b3ac9b', '#8b8473'];
const MOSSY = ['#a6d08a', '#b3ac9b', '#8b8473'];

export default {
  kind: 'thing',
  size: [1.0, 0.85],
  foot: [0.5, 0.74],
  blocks: [{ x: 0, width: 0.62, depth: 0.3 }],
  draw(ctx) {
    drawShadow(ctx, 0.5, 0.73, 0.8);
    drawCube(ctx, { cx: 0.7, cy: 0.56, a: 0.17, b: 0.08, colors: STONE, line: LINE, lineWidth: 0.02 });
    drawCube(ctx, { cx: 0.42, cy: 0.42, a: 0.3, b: 0.14, colors: MOSSY, line: LINE, lineWidth: 0.024 });
    drawCube(ctx, { cx: 0.24, cy: 0.63, a: 0.12, b: 0.058, colors: STONE, line: LINE, lineWidth: 0.018 });
  },
};
