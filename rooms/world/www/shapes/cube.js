// rooms/world/www/shapes/cube.js — the reversible cube: a hexagon cut into
// three diamonds that the eye reads as a cube seen from above or as a corner
// seen from below, and flips between the two. Laid side by side the cubes
// tile the plane ("tumbling blocks"), which is what the floors are made of;
// alone it is a head, a body, a pebble or a house.

// The six corners and the middle of a cube centred at (cx, cy): `a` is half
// its width, `b` a quarter of its height.
function corners(cx, cy, a, b) {
  return {
    top: [cx, cy - 2 * b], upRight: [cx + a, cy - b], downRight: [cx + a, cy + b],
    bottom: [cx, cy + 2 * b], downLeft: [cx - a, cy + b], upLeft: [cx - a, cy - b],
    middle: [cx, cy],
  };
}

function fillFace(ctx, points, fill, line, lineWidth) {
  ctx.beginPath();
  points.forEach(([x, y], index) => (index === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  if (line) {
    ctx.strokeStyle = line;
    ctx.lineWidth = lineWidth;
    ctx.lineJoin = 'round';
    ctx.stroke();
  }
}

// Draw one cube. `colors` are [top, left, right]; `line` (optional) outlines
// the faces.
export function drawCube(ctx, { cx, cy, a, b, colors, line, lineWidth = a * 0.08 }) {
  const c = corners(cx, cy, a, b);
  fillFace(ctx, [c.top, c.upRight, c.middle, c.upLeft], colors[0], line, lineWidth);
  fillFace(ctx, [c.upLeft, c.middle, c.bottom, c.downLeft], colors[1], line, lineWidth);
  fillFace(ctx, [c.upRight, c.downRight, c.bottom, c.middle], colors[2], line, lineWidth);
}

// Fill the rectangle (0, 0)-(width, height) with tumbling blocks. `across`
// cubes fit the width and `rows` double rows the height, so the pattern
// repeats exactly at the rectangle's edges and tiles meet without a seam.
export function drawBlocks(ctx, { width, height, across, rows, colors, line, lineWidth }) {
  const a = width / across / 2;
  const b = height / rows / 6;
  for (let row = -1; row <= rows * 2; row += 1) {
    const cy = row * 3 * b;
    const shift = row % 2 === 0 ? 0 : a;
    for (let col = -1; col <= across; col += 1) {
      drawCube(ctx, { cx: shift + col * 2 * a, cy, a, b, colors, line, lineWidth });
    }
  }
}
