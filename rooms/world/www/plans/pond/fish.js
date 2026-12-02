// rooms/world/www/plans/pond/fish.js — a koi, drawn. Seen from above, as one
// looks into a pond: a body whose scales are tumbling blocks, a tail and
// fins that are impossible triangles, a smooth head with two eyes and two
// barbels. What kind it is says its colours and what patches it may have
// (koi/<kind>/options.js); where the patches lie is each koi's own, drawn
// by chance from its number, so no two koi of a pond are alike.
//
// A koi is drawn in two steps. Its skin is drawn once, straight, nose to the
// right, into a picture of its own (skin). Then the skin is laid along a
// line, slice by slice: a wave that runs down the body while it swims
// (drawSwimming), or a ring, for a brooch (drawCurled). So a frame costs a
// few stamps per koi, however much detail the skin has.
//
// The skin's own measure: 1 is the koi's length, x runs from the tail's tip
// (0) to the nose (1), y from the back's middle line to both sides.

import { generator } from '../../engine/rng.js';
import { drawBlocks } from '../../shapes/cube.js';
import { LINE, alpha } from '../../shapes/colors.js';
import { drawTribar } from '../../shapes/tribar.js';

export const TALL = 0.5;     // a skin's height, fins and all, as a share of its length
const SLICES = 18;
const SKINS_KEPT = 90;
// Half the body's width along its length: [x, half width].
const BODY = [[0.25, 0.036], [0.33, 0.06], [0.45, 0.09], [0.58, 0.107], [0.7, 0.106], [0.8, 0.097],
  [0.88, 0.08], [0.94, 0.056], [0.985, 0.024]];
const HEAD_FROM = 0.795;
const SCALES = { left: 0.2, top: -0.125, width: 0.8, height: 0.25, across: 12, rows: 2 };

function halfWidth(x) {
  for (let index = 1; index < BODY.length; index += 1) {
    if (x <= BODY[index][0]) {
      const [x0, w0] = BODY[index - 1];
      const [x1, w1] = BODY[index];
      return w0 + (w1 - w0) * Math.max(0, (x - x0) / (x1 - x0));
    }
  }
  return 0;
}

// A smooth line through `points`, added to the path that is being traced.
function through(ctx, points) {
  for (let index = 1; index < points.length - 1; index += 1) {
    const [x, y] = points[index];
    const [nextX, nextY] = points[index + 1];
    ctx.quadraticCurveTo(x, y, (x + nextX) / 2, (y + nextY) / 2);
  }
  const [lastX, lastY] = points[points.length - 1];
  ctx.lineTo(lastX, lastY);
}

// The body's outline from x = `from` to the nose and back along the other side.
function traceBody(ctx, from = BODY[0][0]) {
  const side = BODY.filter(([x]) => x > from);
  const start = halfWidth(from);
  ctx.beginPath();
  ctx.moveTo(from, -start);
  through(ctx, [[from, -start], ...side.map(([x, w]) => [x, -w]), [1, 0]]);
  through(ctx, [[1, 0], ...side.map(([x, w]) => [x, w]).reverse(), [from, start]]);
}

// An impossible triangle whose tip points along `angle`, its tip at (x, y).
function fin(ctx, x, y, angle, size, colors, lineWidth, beams = 4) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle + Math.PI / 2);
  drawTribar(ctx, { x: -size / 2, y: -size * 0.06, size, colors, line: alpha(LINE, 0.8), lineWidth, beams });
  ctx.restore();
}

function scales(ctx, colors) {
  ctx.save();
  ctx.translate(SCALES.left, SCALES.top);
  drawBlocks(ctx, { width: SCALES.width, height: SCALES.height, across: SCALES.across, rows: SCALES.rows, colors,
    line: alpha(LINE, 0.2), lineWidth: 0.0035 });
  ctx.restore();
}

// Where this koi's patches lie: [{colors, blots: [{x, y, rx, ry, turn}]}],
// drawn by its own chance from what its kind allows. A patch is a few blots
// run together, so none is a plain round. The kind's first patches lie
// under its later ones (a sanke's black over its red).
function patchesOf(options, chance) {
  const found = [];
  for (const kind of options.patches || []) {
    const [least, most] = kind.count;
    const count = least + Math.floor(chance() * (most - least + 1));
    for (let made = 0; made < count; made += 1) {
      const [small, large] = kind.size;
      const size = small + chance() * (large - small);
      // spread along the back, each in a stretch of its own, so they do not pile up
      const stretch = (kind.along[1] - kind.along[0]) / count;
      const x = kind.along[0] + (made + 0.2 + chance() * 0.6) * stretch;
      const y = (chance() * 2 - 1) * (kind.across || 0.05);
      const blots = [{ x, y, rx: size, ry: size * (0.6 + chance() * 0.4), turn: chance() * Math.PI }];
      for (let more = 0; more < 2; more += 1) {
        const lean = chance() * Math.PI * 2;
        blots.push({ x: x + Math.cos(lean) * size * 0.75, y: y + Math.sin(lean) * size * 0.6,
          rx: size * (0.45 + chance() * 0.3), ry: size * (0.35 + chance() * 0.25), turn: chance() * Math.PI });
      }
      found.push({ colors: kind.colors, blots });
    }
  }
  return found;
}

// Draw the skin of one koi into `ctx`, whose measure is the skin's own.
function drawSkin(ctx, options, seed) {
  const chance = generator(seed);
  const line = 0.011;
  // tail and fins first: the body lies over where they are grown on
  fin(ctx, 0.3, 0, 0, 0.27, options.fins, line, 5);
  for (const side of [-1, 1]) {
    fin(ctx, 0.77, side * 0.075, side * -0.8, 0.125, options.fins, line * 0.8);
    fin(ctx, 0.5, side * 0.075, side * -0.9, 0.075, options.fins, line * 0.7);
  }
  ctx.save();
  traceBody(ctx);
  ctx.clip();
  scales(ctx, options.base);
  const patches = patchesOf(options, chance);
  for (const patch of patches) {
    ctx.save();
    ctx.beginPath();
    for (const blot of patch.blots) {
      ctx.moveTo(blot.x + blot.rx * Math.cos(blot.turn), blot.y + blot.rx * Math.sin(blot.turn));
      ctx.ellipse(blot.x, blot.y, blot.rx, blot.ry, blot.turn, 0, Math.PI * 2);
    }
    ctx.clip();
    scales(ctx, patch.colors);
    ctx.restore();
  }
  // the light on its back
  const light = ctx.createLinearGradient(0, -0.1, 0, 0.1);
  light.addColorStop(0, 'rgba(255, 255, 255, 0)');
  light.addColorStop(0.42, `rgba(255, 255, 255, ${options.shine || 0.16})`);
  light.addColorStop(0.62, 'rgba(255, 255, 255, 0)');
  light.addColorStop(1, 'rgba(20, 30, 40, 0.14)');
  ctx.fillStyle = light;
  ctx.fillRect(0.2, -0.13, 0.82, 0.26);
  ctx.restore();
  // the head: smooth, with what the kind wears on it
  const wide = halfWidth(HEAD_FROM);
  const head = () => {
    traceBody(ctx, HEAD_FROM);
    ctx.quadraticCurveTo(HEAD_FROM - 0.03, 0, HEAD_FROM, -wide);
    ctx.closePath();
  };
  head();
  ctx.fillStyle = options.head;
  ctx.fill();
  const crown = options.crown;
  if (crown && chance() < crown.chance) {
    const size = crown.size[0] + chance() * (crown.size[1] - crown.size[0]);
    ctx.save();
    head();
    ctx.clip();
    ctx.beginPath();
    // a round mark in the middle of the head, or a cap that runs on from the back
    if (crown.round) ctx.ellipse(0.868, 0, size, size * 0.95, 0, 0, Math.PI * 2);
    else ctx.ellipse(HEAD_FROM + size * 0.5, (chance() - 0.5) * 0.05, size * 1.5, size * (0.8 + chance() * 0.6), chance() - 0.5, 0, Math.PI * 2);
    ctx.fillStyle = crown.color;
    ctx.fill();
    ctx.restore();
  }
  ctx.strokeStyle = alpha(LINE, 0.55);
  ctx.lineWidth = line * 0.7;
  ctx.lineCap = 'round';
  ctx.beginPath();                               // the gills, and the fin along its back
  ctx.moveTo(HEAD_FROM, -wide);
  ctx.quadraticCurveTo(HEAD_FROM - 0.03, 0, HEAD_FROM, wide);
  ctx.moveTo(0.37, 0);
  ctx.quadraticCurveTo(0.52, -0.014, 0.67, 0);
  ctx.stroke();
  traceBody(ctx);
  ctx.closePath();
  ctx.strokeStyle = LINE;
  ctx.lineWidth = line;
  ctx.lineJoin = 'round';
  ctx.stroke();
  for (const side of [-1, 1]) {
    ctx.fillStyle = LINE;
    ctx.beginPath();
    ctx.arc(0.915, side * 0.052, 0.0125, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.arc(0.919, side * 0.049, 0.0045, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = alpha(LINE, 0.85);         // a barbel
    ctx.lineWidth = line * 0.6;
    ctx.beginPath();
    ctx.moveTo(0.985, side * 0.02);
    ctx.quadraticCurveTo(1.01, side * 0.04, 0.992, side * 0.062);
    ctx.stroke();
  }
}

const skins = new Map();     // "word/seed/pixels" -> a picture

// The skin of the koi with the number `seed`, of the kind with `options`,
// `pixels` long: a picture pixels x (pixels * TALL), the middle of its
// height the koi's middle line. Asking twice draws once.
export function skin(options, seed, pixels) {
  const length = Math.max(8, Math.round(pixels));
  const key = `${options.word}/${seed}/${length}`;
  if (!skins.has(key)) {
    if (skins.size >= SKINS_KEPT) skins.delete(skins.keys().next().value);
    const picture = document.createElement('canvas');
    picture.width = length;
    picture.height = Math.round(length * TALL);
    const ctx = picture.getContext('2d');
    // the nose's barbels reach a little past 1: the whole skin is drawn a little smaller
    ctx.scale(length * 0.97, length * 0.97);
    ctx.translate(0.005, (picture.height / 2) / (length * 0.97));
    drawSkin(ctx, options, seed);
    skins.set(key, picture);
  }
  return skins.get(key);
}

const shadows = new WeakMap();    // a skin -> its outline, filled dark

// A skin's shadow: the same outline, dark all over.
export function shadowOf(picture) {
  if (!shadows.has(picture)) {
    const shadow = document.createElement('canvas');
    shadow.width = picture.width;
    shadow.height = picture.height;
    const ctx = shadow.getContext('2d');
    ctx.drawImage(picture, 0, 0);
    ctx.globalCompositeOperation = 'source-in';
    ctx.fillStyle = '#0d2a3a';
    ctx.fillRect(0, 0, shadow.width, shadow.height);
    shadows.set(picture, shadow);
  }
  return shadows.get(picture);
}

// Lay a skin along a line. at(share): {x, y, angle} for a share of the
// length from the tail's tip (0) to the nose (1), in the picture's pixels;
// long: how long the laid koi is, in pixels; wide: how much wider than its
// share a slice is stamped (where the line bends, slices must overlap).
function lay(ctx, picture, at, long, wide = 1.25) {
  const slice = picture.width / SLICES;
  const scale = long / picture.width;
  for (let index = 0; index < SLICES; index += 1) {
    const spot = at((index + 0.5) / SLICES);
    ctx.save();
    ctx.translate(spot.x, spot.y);
    ctx.rotate(spot.angle);
    ctx.drawImage(picture, index * slice, 0, slice, picture.height,
      (-slice * wide * scale) / 2, (-picture.height * scale) / 2, slice * wide * scale, picture.height * scale);
    ctx.restore();
  }
}

// A koi that swims: its nose toward `heading`, its middle at (x, y), `long`
// pixels long, its body in the wave of the moment `beat` (which grows as it
// swims), `sway` strong.
export function drawSwimming(ctx, picture, { x, y, heading, long, beat = 0, sway = 1 }) {
  const cos = Math.cos(heading);
  const sin = Math.sin(heading);
  // sideways, a share of the length: the tail swings, the head hardly
  const off = (share) => 0.075 * sway * (1 - share) ** 1.4 * Math.sin(beat - (1 - share) * 4.2);
  lay(ctx, picture, (share) => {
    const along = (share - 0.5) * long;
    const aside = off(share) * long;
    const slope = (off(share + 0.02) - off(share - 0.02)) / 0.04;
    return { x: x + cos * along - sin * aside, y: y + sin * along + cos * aside, angle: heading + Math.atan(slope) };
  }, long);
}

// A koi curled into a ring round (cx, cy), its middle line `radius` from
// there: how it lies on a brooch.
export function drawCurled(ctx, picture, { cx, cy, radius, turn = 0.85 }) {
  const sweep = Math.PI * 2 * turn;
  const start = Math.PI * 0.72;
  lay(ctx, picture, (share) => {
    const angle = start + share * sweep;
    return { x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius, angle: angle + Math.PI / 2 };
  }, radius * sweep, 1.9);
}

// A koi lying still in a gentle curve, its middle at (x, y) of `ctx`, whose
// measure may be anything: for a window, or a kind's own picture. pixels:
// how many of the screen's pixels its length is drawn with.
export function drawStill(ctx, options, seed, { x, y, long, pixels, heading = -0.12, beat = 1.1 }) {
  drawSwimming(ctx, skin(options, seed, pixels), { x, y, heading, long, beat, sway: 0.8 });
}

const KIND = { long: 1.5, wide: 1.7, tall: 0.9 };      // a kind's own picture, in tiles

// What a kind's sprite.js answers (engine/sprites.js says what a sprite
// is): its options, and a picture of one koi of the kind, lying still.
export function kindSprite(options) {
  return {
    kind: 'thing',
    options,
    size: [KIND.wide, KIND.tall],
    foot: [KIND.wide / 2, KIND.tall / 2],
    draw(ctx) {
      const scale = ctx.getTransform().a;        // the screen's pixels per tile of this picture
      drawStill(ctx, options, 1, { x: KIND.wide / 2, y: KIND.tall / 2, long: KIND.long, pixels: KIND.long * scale });
    },
  };
}
