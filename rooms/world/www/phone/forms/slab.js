// rooms/world/www/phone/forms/slab.js — the slab: the form the phone itself
// has. A tall impossible hexagon (www/shapes/polybar.js), six beams round a
// screen, with a point at the top and one at the bottom. It is no rectangle
// on purpose: nothing in this world is, and a slab with square corners would
// be the one thing in it that could be built. The screen is the hole in the
// middle; what the phone shows is cut to it.
//
// On a wide window it stands at the left side, with room above, below and to
// its left, and the world makes room beside it. On a narrow window (a real
// phone held upright) there is no room to put it beside anything: it fills
// the window but for a rim and a strip at the top, where the button that
// takes it out and the name of the place stay in sight, and it has one place.
//
// phone/body.js says what a form is.

import { LINE } from '../../shapes/colors.js';
import { drawPolybar, polybar, trace } from '../../shapes/polybar.js';
import { BEAMS } from '../beams.js';
import { MARGIN } from '../place.js';

const NARROW = 560;            // a window narrower than this is filled but for a rim
const RIM = 8;                 // the rim of a narrow window
const HEAD = 62;               // what stays free above it on a narrow window
const LEAST = { width: 260, height: 300 };
const WIDE = { share: 0.3, least: 330, most: 400 };   // its width on a wide window, as a share of the window's
const TALL = 2.05;             // at most this many times as tall as wide
const ROOM = 260;              // window that must stay free beside it for the world to make room

const GLASS = '#fffaf0';                            // the screen, on the small sign
const EDGE = 2;              // CSS pixels kept free round the outline, for its line
const CAP = { wide: 0.27, tall: 0.2 };       // how high a point is: this share of the width, of the height at most
const BEAM = { share: 0.07, least: 18, most: 30 };     // how thick a beam is, as a share of the width

const between = (value, low, high) => Math.max(low, Math.min(value, high));

// The corners of a tall hexagon in the box (x, y, width, height), its points
// `cap` high: from the top point round by the right.
function tall(x, y, width, height, cap) {
  return [[x + width / 2, y], [x + width, y + cap], [x + width, y + height - cap],
    [x + width / 2, y + height], [x, y + height - cap], [x, y + cap]];
}

export const slab = {
  id: 'slab',
  side: 'left',                // the edge it comes out over
  axis: 'y',                   // the line through its two points runs upright

  size(win) {
    if (win.width < NARROW) {
      return { width: Math.max(LEAST.width, Math.round(win.width - 2 * RIM)),
        height: Math.max(LEAST.height, Math.round(win.height - HEAD - RIM)), free: { x: false, y: false } };
    }
    const width = Math.round(between(win.width * WIDE.share, WIDE.least, WIDE.most));
    const height = Math.round(Math.max(LEAST.height, Math.min(win.height - 2 * MARGIN, width * TALL)));
    return { width, height, free: { x: true, y: true } };
  },

  dock(win, size) {
    if (!size.free.x) return { x: Math.round((win.width - size.width) / 2), y: win.height - size.height - RIM };
    return { x: MARGIN + 6, y: Math.round((win.height - size.height) / 2) };
  },

  // glass: the screen's box with `shoulder` and `hip`, the heights between
  // which its sides are upright.
  shape({ width, height }) {
    const cap = Math.min(width * CAP.wide, height * CAP.tall);
    const thick = between(width * BEAM.share, BEAM.least, BEAM.most);
    const frame = polybar(tall(EDGE, EDGE, width - 2 * EDGE, height - 2 * EDGE, cap), thick);
    // the hole's corners lie in the frame's order: right shoulder, right hip,
    // bottom point, left hip, left shoulder, top point
    const [shoulder, hip, low, , left, high] = frame.hole;
    const glass = { left: left[0], right: shoulder[0], top: high[1], bottom: low[1], shoulder: shoulder[1], hip: hip[1] };
    return { frame, glass, lies: { left: glass.left, right: width - glass.right, top: glass.top,
      bottom: height - glass.bottom, shoulder: glass.shoulder, hip: height - glass.hip } };
  },

  draw(ctx, shape) {
    drawPolybar(ctx, { shape: shape.frame, colors: BEAMS, line: LINE, lineWidth: 2.5 });
    // the screen's rim, drawn once more over the beams' ends
    trace(ctx, shape.frame.hole);
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 2.5;
    ctx.stroke();
  },

  // It covers the window from the side it lies nearer to. Where too little
  // would stay free, nothing makes room: it simply lies over the world.
  cover(win, size, at) {
    const none = { left: 0, right: 0, top: 0, bottom: 0 };
    const middle = at.x + size.width / 2;
    const covered = middle < win.width / 2
      ? { ...none, left: Math.max(0, Math.round(at.x + size.width)) }
      : { ...none, right: Math.max(0, Math.round(win.width - at.x)) };
    return win.width - covered.left - covered.right >= ROOM ? covered : none;
  },
};

// The phone as a small sign, for the button that takes it out: in the
// middle of the box {width, height}.
export function drawSign(ctx, { width, height }) {
  const tallness = Math.min(height - 2, (width - 2) * 1.7);
  const wide = tallness / 1.7;
  const x = (width - wide) / 2;
  const y = (height - tallness) / 2;
  const frame = polybar(tall(x, y, wide, tallness, wide * 0.3), wide * 0.2);
  trace(ctx, frame.outline);
  ctx.fillStyle = GLASS;
  ctx.fill();
  drawPolybar(ctx, { shape: frame, colors: BEAMS, line: LINE, lineWidth: 1.6 });
}
