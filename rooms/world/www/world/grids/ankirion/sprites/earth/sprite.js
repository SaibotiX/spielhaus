// rooms/world/www/world/grids/ankirion/sprites/earth/sprite.js — the card garden's
// ground: raked earth in warm tumbling blocks, with a pebble that is a tiny
// cube here, a tuft of moss that is a tiny impossible triangle there, and now
// and then a fallen petal. It is the plain ground of the place: where
// nothing else lies on it, an old tree can be planted.

import { drawBlocks, drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';

const PEBBLE = ['#efe6d3', '#cfc2a6', '#aa9c80'];
const MOSS = ['#9ccf7f', '#74b262', '#4f9150'];
const PETAL = ['#ffe3ee', '#ffc0d6', '#f59bbb'];

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { chance }) {
    drawBlocks(ctx, { width: 1, height: 1, across: 2, rows: 1, colors: ['#c9a67c', '#bd9a70', '#b08d64'] });
    const luck = chance();
    const x = 0.15 + chance() * 0.6;
    const y = 0.15 + chance() * 0.6;
    if (luck < 0.1) drawCube(ctx, { cx: x, cy: y, a: 0.05, b: 0.026, colors: PEBBLE });
    else if (luck < 0.18) drawTribar(ctx, { x, y, size: 0.19, colors: MOSS, beams: 4 });
    else if (luck < 0.24) drawCube(ctx, { cx: x, cy: y, a: 0.032, b: 0.017, colors: PETAL });
  },
};
