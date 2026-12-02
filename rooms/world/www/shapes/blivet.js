// rooms/world/www/shapes/blivet.js — the devil's fork: two square bars at one
// end that are three round legs at the other. Gate posts, tree trunks and the
// first opponent stand on it.
//
// Six upright lines make five strips. At the top, strips 0-1 and 3-4 are the
// two bars and strip 2 is the air between them; at the bottom, strips 0, 2
// and 4 are the three legs and strips 1 and 3 are air. So strips 1 and 3
// fade out downward and strip 2 fades out upward: the colour does what the
// lines claim, and nowhere is there a place where it could change.

import { alpha } from './colors.js';

function fadingFill(ctx, x0, x1, top, bottom, color, fadeDown) {
  const gradient = ctx.createLinearGradient(0, top, 0, bottom);
  if (fadeDown) {
    gradient.addColorStop(0, color);
    gradient.addColorStop(0.4, color);
    gradient.addColorStop(0.8, alpha(color, 0));
  } else {
    gradient.addColorStop(0.2, alpha(color, 0));
    gradient.addColorStop(0.6, color);
    gradient.addColorStop(1, color);
  }
  ctx.fillStyle = gradient;
  ctx.fillRect(x0, top, x1 - x0, bottom - top);
}

// Draw an upright blivet in the box (x, y, width, height): bars up, legs
// down. `colors` are [bright side, dark side]; `line` outlines it.
export function drawBlivet(ctx, { x, y, width, height, colors, line, lineWidth = width * 0.05 }) {
  const [bright, dark] = colors;
  const strip = width / 5;
  const xs = [0, 1, 2, 3, 4, 5].map((k) => x + k * strip);
  const footHeight = strip * 0.5;
  const bottom = y + height - footHeight / 2;

  ctx.fillStyle = bright;
  ctx.fillRect(xs[0], y, strip, bottom - y);
  fadingFill(ctx, xs[1], xs[2], y, bottom, dark, true);
  fadingFill(ctx, xs[2], xs[3], y, bottom, bright, false);
  fadingFill(ctx, xs[3], xs[4], y, bottom, bright, true);
  const blend = ctx.createLinearGradient(0, y, 0, bottom);
  blend.addColorStop(0, dark);
  blend.addColorStop(1, bright);
  ctx.fillStyle = blend;
  ctx.fillRect(xs[4], y, strip, bottom - y);

  ctx.strokeStyle = line;
  ctx.lineWidth = lineWidth;
  ctx.lineCap = 'round';
  // the three round feet
  for (const k of [0, 2, 4]) {
    ctx.fillStyle = bright;
    ctx.beginPath();
    ctx.ellipse(xs[k] + strip / 2, bottom, strip / 2, footHeight / 2, 0, 0, Math.PI);
    ctx.fill();
    ctx.stroke();
  }
  // the six lines and the two bars' top edges
  ctx.beginPath();
  for (const lineX of xs) {
    ctx.moveTo(lineX, y);
    ctx.lineTo(lineX, bottom);
  }
  ctx.moveTo(xs[0], y);
  ctx.lineTo(xs[2], y);
  ctx.moveTo(xs[3], y);
  ctx.lineTo(xs[5], y);
  ctx.stroke();
}
