// rooms/world/www/ui/picture.js — a small picture that is drawn once: an icon
// on a button, a sign on a screen. A canvas as sharp as the screen it is
// shown on, whose drawing works in CSS pixels.

const SHARP = 3;             // device pixels per CSS pixel at most

// A canvas `width` x `height` CSS pixels, drawn by draw(ctx, {width,
// height}). It is a picture only: it says nothing to a screen reader, so
// whatever carries it says what it is.
export function picture(width, height, draw, className = '') {
  const ratio = Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), SHARP);
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  canvas.setAttribute('aria-hidden', 'true');
  if (className) canvas.className = className;
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  draw(ctx, { width, height });
  return canvas;
}
