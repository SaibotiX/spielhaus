// rooms/world/www/shapes/colors.js — the world's colours and the two things
// sprites do with a colour: make it see-through and make it lighter or
// darker. A sprite names its own colours; what several of them share (the
// outline, the shadow under everything that stands) is here.

export const LINE = '#22313c';                 // every outline
export const SHADOW = 'rgba(20, 30, 40, 0.22)';  // under everything that stands

function channels(hex) {
  const value = parseInt(hex.slice(1), 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

// `hex` (#rrggbb) with the opacity `alpha` (0 = invisible).
export function alpha(hex, opacity) {
  const [r, g, b] = channels(hex);
  return `rgba(${r}, ${g}, ${b}, ${opacity})`;
}

// `hex` moved toward white (amount > 0) or black (amount < 0); amount in -1..1.
export function shade(hex, amount) {
  const target = amount > 0 ? 255 : 0;
  const part = Math.abs(amount);
  const mixed = channels(hex).map((c) => Math.round(c + (target - c) * part));
  return `#${mixed.map((c) => c.toString(16).padStart(2, '0')).join('')}`;
}

// The soft ellipse under a thing whose foot is at (x, y), `width` wide.
export function drawShadow(ctx, x, y, width) {
  ctx.fillStyle = SHADOW;
  ctx.beginPath();
  ctx.ellipse(x, y, width / 2, width / 5, 0, 0, Math.PI * 2);
  ctx.fill();
}
