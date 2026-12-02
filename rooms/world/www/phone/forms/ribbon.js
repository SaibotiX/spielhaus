// rooms/world/www/phone/forms/ribbon.js — the ribbon: a long, flat form, for
// what is read at a glance while something else is watched. It lies across
// the bottom of the window as a film's subtitles do, in the middle, a little
// wider than a third of the window, so that no eye has to travel from one
// corner to the other. Its glass is as high as what it shows needs, and no
// higher.
//
// It is the slab laid on its side and drawn thin: a flat impossible hexagon
// (www/shapes/polybar.js), six beams round the glass, with a point at the
// left and one at the right. The points are its two ends: the player takes
// one and pulls to make it wider or narrower. The line through them is what
// it turns over round.
//
// On a narrow window (a real phone held upright) it is as wide as the window
// but for a rim, and can only be moved up and down.
//
// phone/body.js says what a form is.

import { LINE, shade } from '../../shapes/colors.js';
import { drawPolybar, polybar, trace } from '../../shapes/polybar.js';
import { BEAMS } from '../beams.js';
import { MARGIN } from '../place.js';

const NARROW = 560;            // a window narrower than this is filled from rim to rim
const RIM = 8;                 // the rim of a narrow window
const WIDE = 0.38;             // its width as a share of the window's, until the player chooses
const LEAST = 300;             // CSS pixels it is wide at least
const TALL = { least: 34, share: 0.4 };    // its glass: CSS pixels high at least, this share of the window's height at most
const EDGE = 1.5;              // CSS pixels kept free round the outline, for its line
const BEAM = 8;                // how thick a beam is
const CAP = 24;                // how long a point is
const ROOM = { share: 0.3, least: 150 };   // lying within this much of the window's top or bottom, it has the world make room
// The phone's own beams, in the dusk: the ribbon lies under whatever is
// watched, and a frame that shone would be looked at instead.
const DUSK = BEAMS.map((color) => shade(color, -0.4));

const between = (value, low, high) => Math.max(low, Math.min(value, high));
const NOWHERE = { left: 0, right: 0, top: 0, bottom: 0 };

// The corners of a flat hexagon in the box (x, y, width, height), its points
// `cap` long: from the left point round by the top.
function flat(x, y, width, height, cap) {
  return [[x, y + height / 2], [x + cap, y], [x + width - cap, y],
    [x + width, y + height / 2], [x + width - cap, y + height], [x + cap, y + height]];
}

// The widest it can be in a window.
function most(win) {
  return win.width - 2 * (win.width < NARROW ? RIM : MARGIN);
}

export const ribbon = {
  id: 'ribbon',
  side: 'bottom',              // the edge it comes out over
  axis: 'x',                   // the line through its two points lies flat

  size(win, wish = {}) {
    const narrow = win.width < NARROW;
    const share = typeof wish.wide === 'number' && wish.wide > 0 && wish.wide <= 1 ? wish.wide : WIDE;
    const width = narrow ? most(win) : Math.round(between(win.width * share, Math.min(LEAST, most(win)), most(win)));
    const tall = Math.round(between(wish.tall || 0, TALL.least, Math.max(TALL.least, win.height * TALL.share)));
    return { width, height: Math.round(tall + 2 * (EDGE + BEAM)), free: { x: !narrow, y: true }, ends: narrow ? 0 : Math.round(EDGE + CAP) };
  },

  dock(win, size) {
    return { x: Math.round((win.width - size.width) / 2), y: win.height - size.height - MARGIN };
  },

  // glass: the box of the glass between its two points, where what it shows
  // can lie; `tips`: how far the points reach beyond it.
  shape({ width, height }) {
    const frame = polybar(flat(EDGE, EDGE, width - 2 * EDGE, height - 2 * EDGE, CAP), BEAM);
    // the hole's corners lie in the frame's order: top left, top right, right
    // point, bottom right, bottom left, left point
    const [first, second, right, , low, left] = frame.hole;
    const glass = { left: first[0], right: second[0], top: first[1], bottom: low[1], tips: { left: left[0], right: right[0] } };
    return { frame, glass, lies: { left: glass.left, right: width - glass.right, top: glass.top, bottom: height - glass.bottom } };
  },

  draw(ctx, shape) {
    drawPolybar(ctx, { shape: shape.frame, colors: DUSK, line: LINE, lineWidth: 1.4 });
    trace(ctx, shape.frame.hole);
    ctx.strokeStyle = LINE;
    ctx.lineWidth = 1.4;
    ctx.stroke();
  },

  // It covers the window from the top or the bottom, whichever it lies
  // nearer to, as far as it reaches. Dragged toward the middle of the
  // window, nothing makes room: it simply lies over the world.
  cover(win, size, at) {
    const low = at.y + size.height / 2 >= win.height / 2;
    const reach = Math.round(low ? win.height - at.y : at.y + size.height);
    if (reach <= 0 || reach > Math.max(ROOM.least, win.height * ROOM.share)) return NOWHERE;
    return low ? { ...NOWHERE, bottom: reach } : { ...NOWHERE, top: reach };
  },

  // Its `end` was dragged `by` pixels to the right; the other end stays
  // where it is as far as the window allows.
  stretch(win, size, at, end, by) {
    const room = end === 'right' ? win.width - MARGIN - at.x : at.x + size.width - MARGIN;
    const width = between(size.width + (end === 'right' ? by : -by), Math.min(LEAST, most(win)), Math.min(room, most(win)));
    return { wide: width / win.width, x: end === 'right' ? at.x : at.x + size.width - width };
  },
};
