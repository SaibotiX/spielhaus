// rooms/world/www/engine/collide.js — keeps a walker out of what is solid.
//
// A walker is a circle on the ground. After a step it is pushed out of every
// solid tile and every footprint it overlaps, along the shortest way out.
// Because it is pushed straight out, a walker pressed against a wall keeps
// the part of its step that runs along the wall and slides, and it rounds a
// corner instead of catching on it. Steps are far shorter than the circle,
// so nothing is ever jumped over.

function pushOut(spot, radius, box) {
  const nearestX = Math.max(box.x0, Math.min(spot.x, box.x1));
  const nearestY = Math.max(box.y0, Math.min(spot.y, box.y1));
  const dx = spot.x - nearestX;
  const dy = spot.y - nearestY;
  const distance = Math.hypot(dx, dy);
  if (distance >= radius) return;
  if (distance > 1e-9) {
    spot.x = nearestX + (dx / distance) * radius;
    spot.y = nearestY + (dy / distance) * radius;
    return;
  }
  // The middle is inside the box: leave by the nearest side.
  const ways = [
    [spot.x - box.x0, () => { spot.x = box.x0 - radius; }],
    [box.x1 - spot.x, () => { spot.x = box.x1 + radius; }],
    [spot.y - box.y0, () => { spot.y = box.y0 - radius; }],
    [box.y1 - spot.y, () => { spot.y = box.y1 + radius; }],
  ];
  ways.sort((a, b) => a[0] - b[0]);
  ways[0][1]();
}

// Where a circle of `radius` at (x, y) ends up after moving by (dx, dy).
// solid(tx, ty) says whether a tile is solid; `boxes` are further solid
// rectangles {x0, y0, x1, y1}. All in tiles.
export function move(x, y, dx, dy, radius, solid, boxes = []) {
  const spot = { x: x + dx, y: y + dy };
  for (let pass = 0; pass < 2; pass += 1) {
    const x0 = Math.floor(spot.x - radius);
    const x1 = Math.floor(spot.x + radius);
    const y0 = Math.floor(spot.y - radius);
    const y1 = Math.floor(spot.y + radius);
    for (let ty = y0; ty <= y1; ty += 1) {
      for (let tx = x0; tx <= x1; tx += 1) {
        if (solid(tx, ty)) pushOut(spot, radius, { x0: tx, y0: ty, x1: tx + 1, y1: ty + 1 });
      }
    }
    for (const box of boxes) pushOut(spot, radius, box);
  }
  return spot;
}
