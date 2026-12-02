// rooms/world/www/shapes/polybar.js — the impossible polygon: the impossible
// triangle's kin with as many beams as one likes. Every beam looks fine and
// lies over the next one, all the way round, so the first lies over the last
// and under it at once. The phone's body is one (six beams, drawn tall), and
// so is the nut on its settings; in the world, the frame cards are done at
// (four beams) and the rim of a brooch.
//
// Where the outline comes from. Take any polygon that bulges nowhere inward
// and give each of its sides three lines: the side itself (outer), one half
// a beam further in (middle) and one a whole beam further in (inner). A
// beam's face runs along the outside of its own side, between outer and
// middle, turns the corner and runs on along the inside of the next side,
// between middle and inner. Each face is six points, and together the faces
// fill the band between the outline and the hole exactly. With three sides
// this is the tribar of tribar.js, point for point.

// The line through `from` and `to`, moved `inward` toward `middle`:
// {a, b, c}, the points with a*x + b*y = c.
function side(from, to, middle, inward) {
  const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
  let a = (from[1] - to[1]) / length;
  let b = (to[0] - from[0]) / length;
  if (a * (middle[0] - from[0]) + b * (middle[1] - from[1]) < 0) {
    a = -a;
    b = -b;
  }
  return { a, b, c: a * from[0] + b * from[1] + inward };
}

// Where two lines cross.
function meet(first, second) {
  const span = first.a * second.b - second.a * first.b;
  return [(first.c * second.b - second.c * first.b) / span, (first.a * second.c - second.a * first.c) / span];
}

// The polybar on the polygon `corners` ([[x, y], …], in order round it) with
// beams `thick` wide: {faces: one list of six [x, y] per side, outline, hole}.
export function polybar(corners, thick) {
  const count = corners.length;
  const middle = [0, 1].map((axis) => corners.reduce((sum, corner) => sum + corner[axis], 0) / count);
  const lines = (inward) => corners.map((corner, k) => side(corner, corners[(k + 1) % count], middle, inward));
  const outer = lines(0);
  const half = lines(thick / 2);
  const inner = lines(thick);
  const at = (list, k) => list[(k + count) % count];
  const faces = corners.map((_, k) => [
    meet(at(half, k), at(outer, k - 1)), meet(at(outer, k), at(half, k - 1)),
    meet(at(outer, k), at(half, k + 1)), meet(at(half, k + 1), at(inner, k + 2)),
    meet(at(inner, k + 2), at(inner, k + 1)), meet(at(inner, k + 1), at(half, k)),
  ]);
  return {
    faces,
    outline: faces.flatMap((face) => [face[0], face[1]]),
    hole: corners.map((_, k) => meet(at(inner, k), at(inner, k + 1))),
  };
}

// The corners of a polygon with `count` equal sides around (cx, cy), its
// first corner straight up unless it is turned by `turn` (in parts of a
// whole turn).
export function regular(count, cx, cy, radius, turn = 0) {
  return Array.from({ length: count }, (_, k) => {
    const angle = (k / count + turn) * Math.PI * 2 - Math.PI / 2;
    return [cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius];
  });
}

// Trace a list of points as one closed path.
export function trace(ctx, points) {
  ctx.beginPath();
  points.forEach(([x, y], index) => (index === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
  ctx.closePath();
}

// Draw a polybar (what polybar() answers). `colors` are the faces' fills,
// taken in turn round the shape: three of them read as three sides of one
// beam where the number of beams is a multiple of three. `line` (optional)
// outlines every face.
export function drawPolybar(ctx, { shape, colors, line, lineWidth = 1 }) {
  shape.faces.forEach((face, index) => {
    trace(ctx, face);
    ctx.fillStyle = colors[index % colors.length];
    ctx.fill();
    if (line) {
      ctx.strokeStyle = line;
      ctx.lineWidth = lineWidth;
      ctx.lineJoin = 'round';
      ctx.stroke();
    }
  });
}
