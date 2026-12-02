// rooms/world/www/shapes/tribar.js — the impossible triangle: three beams that
// each look fine and cannot meet. Trees, roofs, the player's cloak and the
// duel's shape are all made of it.
//
// Where the outline comes from: three beams of length L with a square
// section, along x, y and z, joined end to end; looked at along (1,1,1), the
// end of the third lands on the start of the first. Each of the three
// visible directions shows one L-shaped face that runs along the outside of
// one side and the inside of the next. On a triangular lattice (i along
// +x, j at 60 degrees) the first face is the six points below; the other two
// are the same face turned by a third of a circle about the middle.

const RISE = Math.sqrt(3) / 2;

// Lattice point (i, j) on the plane, y pointing down.
function plane(i, j) {
  return [i + j / 2, -j * RISE];
}

// The turn by 120 degrees that carries each face onto the next.
function turn([i, j], L) {
  return [-i - j + L - 1, i];
}

// The tribar for beams of length `L` (5 is the classic look; smaller is
// chunkier), fitted into a box one unit wide: {faces: three lists of [x, y],
// outline, hole, centre: [x, y], height}.
export function tribar(L = 5) {
  const first = [[-1, 0], [0, -1], [L, -1], [1, L - 2], [1, L - 3], [L - 2, 0]];
  const second = first.map((p) => turn(p, L));
  const third = second.map((p) => turn(p, L));
  const scale = 1 / (L + 1);
  const fit = ([i, j]) => {
    const [x, y] = plane(i, j);
    return [(x + 1) * scale, (y + L * RISE) * scale];
  };
  return {
    faces: [first, second, third].map((face) => face.map(fit)),
    outline: [[0, -1], [L, -1], [L, 0], [0, L], [-1, L], [-1, 0]].map(fit),
    hole: [[1, 1], [L - 3, 1], [1, L - 3]].map(fit),
    centre: fit([(L - 1) / 3, (L - 1) / 3]),
    height: RISE,
  };
}

function trace(ctx, points, x, y, size) {
  ctx.beginPath();
  points.forEach(([px, py], index) => {
    if (index === 0) ctx.moveTo(x + px * size, y + py * size);
    else ctx.lineTo(x + px * size, y + py * size);
  });
  ctx.closePath();
}

// Draw a tribar `size` wide with its top-left corner at (x, y). `colors` are
// the three faces' fills; `line` (optional) outlines every face.
export function drawTribar(ctx, { x, y, size, colors, line, lineWidth = size * 0.03, beams = 5 }) {
  const shape = tribar(beams);
  shape.faces.forEach((face, index) => {
    trace(ctx, face, x, y, size);
    ctx.fillStyle = colors[index];
    ctx.fill();
    if (line) {
      ctx.strokeStyle = line;
      ctx.lineWidth = lineWidth;
      ctx.lineJoin = 'round';
      ctx.stroke();
    }
  });
}

// The path of the whole band (outline minus hole), for clipping: what is
// filled afterwards with the even-odd rule stays inside the tribar.
export function traceBand(ctx, { x, y, size, beams = 5 }) {
  const shape = tribar(beams);
  ctx.beginPath();
  for (const points of [shape.outline, shape.hole]) {
    points.forEach(([px, py], index) => {
      if (index === 0) ctx.moveTo(x + px * size, y + py * size);
      else ctx.lineTo(x + px * size, y + py * size);
    });
    ctx.closePath();
  }
}
