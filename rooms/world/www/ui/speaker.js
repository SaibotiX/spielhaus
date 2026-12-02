// rooms/world/www/ui/speaker.js — a character speaking in a window: its
// picture (its sprite, standing, drawn large into a small canvas of its own)
// and what it says beside it. Every game's meeting and farewell use it.

import { el } from './dom.js';

const PIXELS_PER_TILE = 96;

// sprite: an actor's Sprite (engine/sprites.js).
export function portrait(sprite) {
  const [width, height] = sprite.def.size;
  const canvas = el('canvas', { class: 'wd-portrait', width: Math.ceil(width * PIXELS_PER_TILE),
    height: Math.ceil(height * PIXELS_PER_TILE) });
  const ctx = canvas.getContext('2d');
  ctx.scale(PIXELS_PER_TILE, PIXELS_PER_TILE);
  sprite.def.draw(ctx, { facing: 0, frame: 0, frames: sprite.frames, variant: 0 });
  return canvas;
}

// The character with its lines, one paragraph each.
export function speaker(sprite, lines) {
  return el('div', { class: 'wd-speaker' }, [
    portrait(sprite),
    el('div', { class: 'wd-speech' }, lines.map((line) => el('p', { text: line }))),
  ]);
}
