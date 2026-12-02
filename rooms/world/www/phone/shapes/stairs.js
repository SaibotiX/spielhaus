// rooms/world/www/phone/shapes/stairs.js — the impossible staircase: four flights
// round a yard, every step one rise higher than the one before, and the last
// step leads onto the first. Whoever walks them climbs for ever and arrives
// nowhere. The phone counts steps under this sign. It is a shape of the
// phone alone: the world is drawn from www/shapes/.
//
// Where the picture comes from. The walk goes over square treads, one unit
// long: so many to the right, so many toward the viewer, fewer to the left
// and fewer away again, each tread a little higher than the last. Looked at
// from above and from a corner, a tread that lies further back stands higher
// in the picture, and so does one that lies higher up: the two cannot be
// told apart. The rise is chosen so that the climb of a whole round is
// exactly what the walk falls short of its start, and the picture closes.
// Each tread is a thin slab; drawn from the back to the front, every slab
// lies rightly over its neighbours, and the round is right nowhere.

const ACROSS = Math.sqrt(3) / 2;   // half a tread's width in the picture
const DEEP = 0.5;                  // half its height
const WAYS = [[1, 0], [0, 1], [-1, 0], [0, -1]];

// A point of the stairs in the picture: x and y on the floor, z up.
function picture(x, y, z) {
  return [(x - y) * ACROSS, (x + y) * DEEP - z];
}

// The stairs for `flights` ([right, near, left, away]: how many steps each
// way; the first two must outnumber the last two by the same amount), their
// slabs `skirt` rises thick, fitted into a box one unit wide: {steps: the
// slabs from the back of the picture to its front, each {level, top, left,
// right} with four [x, y] per face; after: the tread the walk comes to after
// its last step; height}.
export function stairs(flights = [6, 5, 3, 2], skirt = 2.2) {
  const [right, near, left, away] = flights;
  if (!(right - left === near - away && right > left && left > 0 && away > 0)) {
    throw new Error(`stairs: the flights ${flights} do not close`);
  }
  const count = right + near + left + away;
  const rise = (DEEP * (right + near - left - away)) / count;
  const cells = [];
  let spot = [0, 0];
  flights.forEach((steps, way) => {
    for (let step = 0; step < steps; step += 1) {
      cells.push(spot);
      spot = [spot[0] + WAYS[way][0], spot[1] + WAYS[way][1]];
    }
  });
  const slab = ([x, y], level) => {
    const z = level * rise;
    const low = z - skirt * rise;
    return {
      level, depth: x + y,
      top: [picture(x, y, z), picture(x + 1, y, z), picture(x + 1, y + 1, z), picture(x, y + 1, z)],
      left: [picture(x, y + 1, z), picture(x + 1, y + 1, z), picture(x + 1, y + 1, low), picture(x, y + 1, low)],
      right: [picture(x + 1, y, z), picture(x + 1, y + 1, z), picture(x + 1, y + 1, low), picture(x + 1, y, low)],
    };
  };
  const slabs = cells.map(slab);
  const all = slabs.flatMap((one) => [...one.top, ...one.left, ...one.right]);
  const minX = Math.min(...all.map((point) => point[0]));
  const minY = Math.min(...all.map((point) => point[1]));
  const scale = 1 / (Math.max(...all.map((point) => point[0])) - minX);
  const fit = (points) => points.map(([x, y]) => [(x - minX) * scale, (y - minY) * scale]);
  const fitted = ({ level, top, left: leftFace, right: rightFace }) => ({
    level, top: fit(top), left: fit(leftFace), right: fit(rightFace) });
  return {
    steps: [...slabs].sort((a, b) => a.depth - b.depth || a.level - b.level).map(fitted),
    after: fitted(slab(spot, count)),
    height: (Math.max(...all.map((point) => point[1])) - minY) * scale,
  };
}

function fill(ctx, points, x, y, size, color, line, lineWidth) {
  ctx.beginPath();
  points.forEach(([px, py], index) => {
    if (index === 0) ctx.moveTo(x + px * size, y + py * size);
    else ctx.lineTo(x + px * size, y + py * size);
  });
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  if (line) {
    ctx.strokeStyle = line;
    ctx.lineWidth = lineWidth;
    ctx.lineJoin = 'round';
    ctx.stroke();
  }
}

// Draw the stairs `size` wide with their top-left corner at (x, y).
// `colors` are [tread, left wall, right wall]; `line` (optional) outlines
// every face.
export function drawStairs(ctx, { x, y, size, colors, line, lineWidth = size * 0.012, flights, skirt }) {
  for (const step of stairs(flights, skirt).steps) {
    fill(ctx, step.left, x, y, size, colors[1], line, lineWidth);
    fill(ctx, step.right, x, y, size, colors[2], line, lineWidth);
    fill(ctx, step.top, x, y, size, colors[0], line, lineWidth);
  }
}
