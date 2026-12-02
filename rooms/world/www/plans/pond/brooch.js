// rooms/world/www/plans/pond/brooch.js — a brooch: what a koi becomes when it
// leaves the pond for the tree. The koi itself, curled into a ring on dark
// enamel, in a rim that is a small impossible hexagon of gold. It is the same
// koi, patch for patch (fish.js draws both from its number), in a tenth of
// the room.

import { LINE } from '../../shapes/colors.js';
import { drawPolybar, polybar, regular, trace } from '../../shapes/polybar.js';
import { drawCurled, skin } from './fish.js';

const GOLD = ['#ffe9a3', '#f2bd45', '#c98a1c'];
const STAMPS_KEPT = 400;
const ENAMEL = '#1d4458';
const RIM = 0.24;            // how thick the rim is, as a share of the brooch's radius
const SKIN = 3.4;            // the koi's skin is drawn this many radii long

// Draw the brooch of the koi with the number `seed`, of the kind with
// `options`, round (cx, cy) with the outer `radius`, in the pixels of `ctx`.
export function drawBrooch(ctx, { options, seed, cx, cy, radius }) {
  const shape = polybar(regular(6, cx, cy, radius, 1 / 12), radius * RIM);
  ctx.save();
  trace(ctx, shape.hole);
  ctx.fillStyle = ENAMEL;
  ctx.fill();
  ctx.clip();
  drawCurled(ctx, skin(options, seed, radius * SKIN), { cx, cy, radius: radius * 0.36 });
  ctx.restore();
  drawPolybar(ctx, { shape, colors: GOLD, line: LINE, lineWidth: Math.max(1, radius * 0.06) });
}

const stamps = new Map();    // "word/seed/radius" -> a small picture

// The brooch as a picture of its own, radius * 2 + 2 pixels wide, for
// whoever stamps many of them every frame (a tree). Asking twice draws once.
export function stamp(options, seed, radius) {
  const size = Math.max(4, Math.round(radius * 2) + 2);
  const key = `${options.word}/${seed}/${size}`;
  if (!stamps.has(key)) {
    if (stamps.size >= STAMPS_KEPT) stamps.delete(stamps.keys().next().value);
    const picture = document.createElement('canvas');
    picture.width = size;
    picture.height = size;
    drawBrooch(picture.getContext('2d'), { options, seed, cx: size / 2, cy: size / 2, radius: size / 2 - 1 });
    stamps.set(key, picture);
  }
  return stamps.get(key);
}

// An empty place for a brooch: the rim's shadow, where one will hang.
export function drawPlace(ctx, { cx, cy, radius }) {
  trace(ctx, regular(6, cx, cy, radius * 0.8, 1 / 12));
  ctx.fillStyle = 'rgba(20, 30, 40, 0.16)';
  ctx.fill();
}
