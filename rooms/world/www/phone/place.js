// rooms/world/www/phone/place.js — where a body of the phone lies in the
// window: where it comes to rest, what a drag makes of it, where it is while
// it is away, and how its resting place is found again in a window of
// another size. All in CSS pixels; nothing here draws or remembers, so it is
// the same in a test.
//
// A body lies over the world and never fills the window: the world stays in
// sight beside it. The player drags it wherever it is wanted, and it stays
// there. Dragged so far over an edge that a good part of it hangs out of the
// window, it is put away when it is let go: that is how one gets rid of it
// without looking for a button. Let go anywhere else, it comes to rest
// wholly inside the window.
//
// What differs from one body to the next is its form's to say (forms/): how
// large it is for a window, where it comes out when nobody has put it
// elsewhere (its dock), and along which ways it can be moved at all there.
// So a size is {width, height, free: {x, y}}; along a way that is not free a
// body has one place, its dock's, and goes back to it when it is let go.

export const MARGIN = 16;      // kept free between a resting body and the window's edge
// Let go while it hangs this share of itself over an edge, and so many CSS
// pixels at least, it is put away. The pixels are for a body that is thin:
// a third of a ribbon is a slip of the hand, not a wish to be rid of it.
const AWAY = { share: 0.3, pixels: 40 };

const between = (value, low, high) => Math.max(low, Math.min(value, high));

// `at` moved so that the body lies wholly inside the window, and at its
// dock along every way it cannot be moved.
export function inside(win, size, at, dock) {
  return {
    x: size.free.x ? between(at.x, MARGIN, Math.max(MARGIN, win.width - size.width - MARGIN)) : dock.x,
    y: size.free.y ? between(at.y, MARGIN, Math.max(MARGIN, win.height - size.height - MARGIN)) : dock.y,
  };
}

// How far it hangs over the window's edge: {side: 'left' | 'right' | 'top'
// | 'bottom', share: the part of its width or height that is outside, far:
// how near it is to being put away when let go, from 0 (not at all) to 1
// (it is)}; the side it hangs over most.
export function beyond(win, size, at) {
  const [side, pixels, whole] = [
    ['left', -at.x, size.width], ['right', at.x + size.width - win.width, size.width],
    ['top', -at.y, size.height], ['bottom', at.y + size.height - win.height, size.height],
  ].sort((a, b) => b[1] / b[2] - a[1] / a[2])[0];
  const share = Math.max(0, pixels / whole);
  return { side, share, far: Math.max(0, Math.min(1, share / AWAY.share, pixels / AWAY.pixels)) };
}

// The body is let go at `at`: {away: the side it is put away over, or null;
// at: where it comes to rest when it stays}.
export function letGo(win, size, at, dock) {
  const over = beyond(win, size, at);
  return { away: over.far >= 1 ? over.side : null, at: inside(win, size, at, dock) };
}

// How much of it shows while it is dragged: 1 inside the window, fading
// toward the point where letting go puts it away.
export function showing(win, size, at) {
  return 1 - 0.6 * beyond(win, size, at).far;
}

// Where it lies when it is put away over `side`, seen from `at`: just out of
// the window, so that it slides out and in.
export function gone(win, size, at, side) {
  if (side === 'right') return { x: win.width + MARGIN, y: at.y };
  if (side === 'top') return { x: at.x, y: -size.height - MARGIN };
  if (side === 'bottom') return { x: at.x, y: win.height + MARGIN };
  return { x: -size.width - MARGIN, y: at.y };
}

// A resting place as shares of the room it has to move in, so that it is
// found again in a window of another size: {x, y}, each from 0 to 1.
export function shares(win, size, at) {
  const share = (value, room) => (room > 0 ? between((value - MARGIN) / room, 0, 1) : 0);
  return { x: share(at.x, win.width - size.width - 2 * MARGIN), y: share(at.y, win.height - size.height - 2 * MARGIN) };
}

// The resting place for what shares() answered. Along a way that was never
// kept, that is no share, or that is not free in this window, it is the dock.
export function fromShares(win, size, kept, dock) {
  const fine = (value) => typeof value === 'number' && value >= 0 && value <= 1;
  const along = (way, room) => (size.free[way] && kept && fine(kept[way]) ? MARGIN + kept[way] * room : dock[way]);
  return inside(win, size, {
    x: along('x', win.width - size.width - 2 * MARGIN),
    y: along('y', win.height - size.height - 2 * MARGIN),
  }, dock);
}
