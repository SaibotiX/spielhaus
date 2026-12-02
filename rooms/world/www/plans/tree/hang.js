// rooms/world/www/plans/tree/hang.js — a tree that carries brooches, as rules
// alone: where on its crown the brooches hang, how large one may be drawn
// there, and where in its place an old tree may be planted.
//
// Nothing here draws, so it is the same in a test.

const GOLDEN = Math.PI * (3 - Math.sqrt(5));     // the turn from one seed of a sunflower to the next
const INSET = 0.84;          // how far toward the crown's edge the outermost brooch hangs

// Where `count` brooches hang in a crown: an ellipse {x, y, rx, ry}, in the
// measure of the tree's own picture. They are spread as a sunflower spreads
// its seeds, from the middle outward, so a tree fills evenly whatever it
// holds, and the first brooch hangs in its heart: [{x, y}], in the order
// the brooches come.
export function places(crown, count) {
  return Array.from({ length: count }, (_, index) => {
    const out = Math.sqrt((index + 0.5) / count) * INSET;
    const angle = index * GOLDEN + 0.5;
    return { x: crown.x + Math.cos(angle) * out * crown.rx, y: crown.y + Math.sin(angle) * out * crown.ry };
  });
}

// The largest radius a brooch may have at these places without touching its
// neighbour (and never more than `most`).
export function radiusFor(spots, most) {
  let nearest = Infinity;
  for (let one = 0; one < spots.length; one += 1) {
    for (let other = one + 1; other < spots.length; other += 1) {
      nearest = Math.min(nearest, Math.hypot(spots[one].x - spots[other].x, spots[one].y - spots[other].y));
    }
  }
  return Math.min(most, nearest / 2);
}

// May an old tree be planted on the tile `spot` ({ground, bare}, as the
// grid says it; null where the grid has no tile)? Only on plain ground: the
// ground the standing tree stands on (`own`), with nothing else on the tile
// or about it, and no tree there already (taken: [{dx, dy}], and (dx, dy)
// is where the tile lies from the standing tree).
export function plantable(spot, own, dx, dy, taken) {
  if (!spot || !spot.bare || (dx === 0 && dy === 0)) return false;
  if (spot.ground.length !== own.ground.length || spot.ground.some((name, index) => name !== own.ground[index])) return false;
  return !taken.some((tree) => tree.dx === dx && tree.dy === dy);
}
