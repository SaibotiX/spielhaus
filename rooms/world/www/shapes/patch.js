// rooms/world/www/shapes/patch.js — a patch of something lying on a tile's
// floor (a road's dirt, a lake's water). Toward a neighbour of the same kind
// the patch runs to the tile's edge, so the patches join; toward any other
// neighbour it keeps a margin and rounds its corners, so a road has an edge
// and a lake a shore.

// How far a patch reaches past the tile's edge toward a neighbour of its own
// kind. The tile is drawn clipped to itself, so nothing of this shows; it
// only keeps the patch's outline off the seam, where it would draw a line
// between two tiles that are one road.
const OVERLAP = 0.2;

// Trace the patch on the unit tile. same: {n, e, s, w}, true where the
// neighbour is of the same kind. `margin` is the gap kept elsewhere; `rough`
// (0..1) lets each gap vary by that share, fed by `chance`.
export function tracePatch(ctx, same, { margin, rough = 0, chance = () => 0.5 }) {
  const gap = (joined) => (joined ? -OVERLAP : margin * (1 + (chance() * 2 - 1) * rough));
  const left = gap(same.w);
  const top = gap(same.n);
  const right = 1 - gap(same.e);
  const bottom = 1 - gap(same.s);
  // A corner is round only where both of its sides are open.
  const round = (first, second) => (first || second ? 0 : margin * 1.6);
  const corners = [round(same.n, same.w), round(same.n, same.e), round(same.s, same.e), round(same.s, same.w)];
  ctx.beginPath();
  ctx.moveTo(left + corners[0], top);
  ctx.lineTo(right - corners[1], top);
  ctx.quadraticCurveTo(right, top, right, top + corners[1]);
  ctx.lineTo(right, bottom - corners[2]);
  ctx.quadraticCurveTo(right, bottom, right - corners[2], bottom);
  ctx.lineTo(left + corners[3], bottom);
  ctx.quadraticCurveTo(left, bottom, left, bottom - corners[3]);
  ctx.lineTo(left, top + corners[0]);
  ctx.quadraticCurveTo(left, top, left + corners[0], top);
  ctx.closePath();
}
