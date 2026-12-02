// rooms/world/www/engine/sprites.js — fetches a sprite's folder and turns its
// drawing into pictures the frame loop can stamp.
//
// A sprite is a folder with a sprite.js whose default export says what it is:
//   kind 'ground'  a tile's floor: {walk, draw(ctx, tile)}. Drawn straight
//                  into a ground chunk, once, with what the tile needs to know
//                  about its neighbours (engine/ground.js).
//   kind 'thing'   something that stands still: {size, foot, blocks?,
//                  variants?, draw(ctx, pose)}. blocks are what cannot be
//                  walked through: [{x, width, depth}] in tiles, x from the
//                  foot sideways, depth from the foot away from the viewer.
//   kind 'actor'   something that moves: {options, size, foot, frames,
//                  facings?, draw(ctx, pose)}.
// `size` is the drawing's box in tiles, `foot` the point of that box that
// stands on the ground. draw() works in tiles with the box's top-left at
// (0, 0); pose is {facing, frame, frames, variant}. Facings are 0 down,
// 1 left, 2 right, 3 up.
//
// Things and actors are drawn once per scale into a sheet (a column per
// frame, a row per facing and variant); a frame then costs one drawImage.

const sprites = new Map();   // folder -> Promise of a Sprite

export class Sprite {
  constructor(folder, def) {
    this.folder = folder;
    this.def = def;
    this.kind = def.kind;
    this.frames = def.frames || 1;
    this.facings = def.facings || 1;
    this.variants = def.variants || 1;
    this.sheet = null;
    this.scale = 0;
  }

  // Draw the sheet for `scale` device pixels per tile (a no-op when it is
  // already that, and for ground sprites, which have no sheet).
  prepare(scale) {
    if (this.kind === 'ground' || this.scale === scale) return;
    const [width, height] = this.def.size;
    this.cellWidth = Math.ceil(width * scale);
    this.cellHeight = Math.ceil(height * scale);
    const sheet = document.createElement('canvas');
    sheet.width = this.cellWidth * this.frames;
    sheet.height = this.cellHeight * this.facings * this.variants;
    const ctx = sheet.getContext('2d');
    for (let variant = 0; variant < this.variants; variant += 1) {
      for (let facing = 0; facing < this.facings; facing += 1) {
        for (let frame = 0; frame < this.frames; frame += 1) {
          ctx.save();
          ctx.translate(frame * this.cellWidth, (variant * this.facings + facing) * this.cellHeight);
          ctx.beginPath();
          ctx.rect(0, 0, this.cellWidth, this.cellHeight);
          ctx.clip();
          ctx.scale(scale, scale);
          this.def.draw(ctx, { facing, frame, frames: this.frames, variant });
          ctx.restore();
        }
      }
    }
    this.sheet = sheet;
    this.scale = scale;
  }

  // Stamp one frame with the sprite's foot at the device pixel (x, y).
  draw(ctx, x, y, pose = {}) {
    // a sprite drawn for one facing looks the same whichever way it walks
    const row = (pose.variant || 0) * this.facings + (pose.facing || 0) % this.facings;
    const column = (pose.frame || 0) % this.frames;
    const [footX, footY] = this.def.foot;
    ctx.drawImage(this.sheet, column * this.cellWidth, row * this.cellHeight,
      this.cellWidth, this.cellHeight,
      Math.round(x - footX * this.scale), Math.round(y - footY * this.scale),
      this.cellWidth, this.cellHeight);
  }
}

// The sprite of `folder` (a path under www/, such as 'characters/player').
// Asking twice fetches once.
export function loadSprite(folder) {
  if (!sprites.has(folder)) {
    sprites.set(folder, import(`../${folder}/sprite.js`).then((module) => new Sprite(folder, module.default)));
  }
  return sprites.get(folder);
}
