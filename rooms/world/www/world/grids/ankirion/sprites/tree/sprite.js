// rooms/world/www/world/grids/ankirion/sprites/tree/sprite.js — the tree of
// the card garden, on which the koi that left the pond hang as brooches: a cherry
// in blossom, its crown four impossible triangles laid over each other, its
// trunk a devil's fork. Four kinds: the first is the tree that stands by
// the pond, in pink; the others are how an old tree looks once it is
// planted out again (in white blossom, in autumn red, in summer green), so
// a row of them does not look like one tree four times.
//
// `crown` says where brooches can hang (the plan "tree" spreads them over
// it): an ellipse in the measure of this picture.

import { LINE, alpha, drawShadow } from '../../../../../shapes/colors.js';
import { drawBlivet } from '../../../../../shapes/blivet.js';
import { drawCube } from '../../../../../shapes/cube.js';
import { drawTribar } from '../../../../../shapes/tribar.js';
import { generator } from '../../../../../engine/rng.js';

const MIDDLE = 1.6;
const GROUND = 3.3;
const TRUNK = ['#a27a57', '#6b4a33'];
const CROWNS = [
  { leaves: ['#ffd3e2', '#f7a8c4', '#e27fa5'], bloom: ['#fff4f8', '#ffdbe8', '#ffc1d6'] },
  { leaves: ['#fbf7f0', '#e9e0d2', '#cfc4b2'], bloom: ['#ffffff', '#fff3d6', '#ffe6ad'] },
  { leaves: ['#ffb38a', '#ec7a4d', '#c4502f'], bloom: ['#ffe08a', '#ffc94d', '#f2a93b'] },
  { leaves: ['#a8dc8c', '#72b866', '#4a9354'], bloom: ['#e2f5c9', '#c6e8a4', '#a6d583'] },
];
// the four triangles of a crown, from the back to the front: [left, top, size]
const BOUGHS = [[0.3, 0.42, 2.6], [0.05, 1.42, 1.55], [1.6, 1.42, 1.55], [0.8, 0.2, 1.6]];

export default {
  kind: 'thing',
  size: [3.2, 3.45],
  foot: [MIDDLE, GROUND],
  variants: CROWNS.length,
  blocks: [{ x: 0, width: 0.7, depth: 0.42 }],
  crown: { x: MIDDLE, y: 1.72, rx: 1.12, ry: 0.92 },
  draw(ctx, { variant }) {
    const { leaves, bloom } = CROWNS[variant];
    drawShadow(ctx, MIDDLE, GROUND, 2.0);
    drawBlivet(ctx, { x: MIDDLE - 0.33, y: 2.5, width: 0.66, height: GROUND - 2.5 + 0.05, colors: TRUNK, line: LINE,
      lineWidth: 0.028 });
    for (const [left, top, size] of BOUGHS) {
      drawTribar(ctx, { x: left, y: top, size, colors: leaves, line: LINE, lineWidth: 0.034 });
    }
    // blossoms, sprinkled over the crown: the same on every tree of a kind
    const chance = generator(977 + variant * 131);
    for (let made = 0; made < 26; made += 1) {
      const angle = chance() * Math.PI * 2;
      const out = Math.sqrt(chance()) * 0.98;
      const size = 0.045 + chance() * 0.035;
      drawCube(ctx, { cx: MIDDLE + Math.cos(angle) * out * 1.2, cy: 1.65 + Math.sin(angle) * out * 1.0, a: size, b: size * 0.52,
        colors: bloom, line: alpha(LINE, 0.35), lineWidth: 0.008 });
    }
  },
};
