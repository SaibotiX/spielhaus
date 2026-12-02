// rooms/world/www/engine/ground.js — the floor of the world, drawn in chunks,
// and the render distance.
//
// A chunk is CHUNK x CHUNK tiles drawn once into its own picture; a frame
// then only stamps the few chunks under the window. Chunks exist for the
// window plus a ring of KEEP_CHUNKS; one more ring further out they are
// thrown away, so memory follows the player instead of growing with the
// world. At most one chunk is drawn per frame, the nearest first: the ring
// is ready before the player reaches it, and a frame never stalls on
// drawing floor.
//
// Each chunk also lists what stands on its tiles (a grid's things, the
// between's trees), sorted from back to front, for the frame to weave the
// moving characters into.

import { placeGenerator, placeSeed } from './rng.js';
import { CHUNK, KEEP_CHUNKS } from './settings.js';

const AROUND = { n: [0, -1], e: [1, 0], s: [0, 1], w: [-1, 0] };

export class Ground {
  constructor(world) {
    this.world = world;
    this.chunks = new Map();     // "space/cx/cy" -> {cx, cy, picture, things}
    this.scale = 0;
  }

  // Throw away the chunks that overlap `rect` (tiles), or all of them.
  forget(space, rect) {
    for (const [key, chunk] of this.chunks) {
      const x0 = chunk.cx * CHUNK;
      const y0 = chunk.cy * CHUNK;
      const overlaps = !rect || (key.startsWith(`${space}/`) && x0 < rect.x1 && x0 + CHUNK > rect.x0
        && y0 < rect.y1 && y0 + CHUNK > rect.y0);
      if (overlaps) this.chunks.delete(key);
    }
  }

  // Keep the chunks around `view` (tiles of `space`) drawn for `scale` device
  // pixels per tile: forget what is out of range, draw one that is missing.
  // Answers whether it drew one (the start calls it until it answers no).
  tend(space, view, scale) {
    if (scale !== this.scale) {
      this.chunks.clear();
      this.scale = scale;
    }
    const range = (margin) => ({
      x0: Math.floor(view.x0 / CHUNK) - margin, x1: Math.floor(view.x1 / CHUNK) + margin,
      y0: Math.floor(view.y0 / CHUNK) - margin, y1: Math.floor(view.y1 / CHUNK) + margin,
    });
    const far = range(KEEP_CHUNKS + 1);
    for (const [key, chunk] of this.chunks) {
      const inside = key.startsWith(`${space}/`) && chunk.cx >= far.x0 && chunk.cx <= far.x1
        && chunk.cy >= far.y0 && chunk.cy <= far.y1;
      if (!inside) this.chunks.delete(key);
    }
    const near = range(KEEP_CHUNKS);
    const midX = (view.x0 + view.x1) / 2 / CHUNK - 0.5;
    const midY = (view.y0 + view.y1) / 2 / CHUNK - 0.5;
    let best = null;
    for (let cy = near.y0; cy <= near.y1; cy += 1) {
      for (let cx = near.x0; cx <= near.x1; cx += 1) {
        if (this.chunks.has(`${space}/${cx}/${cy}`)) continue;
        const rect = { x0: cx * CHUNK, y0: cy * CHUNK, x1: (cx + 1) * CHUNK, y1: (cy + 1) * CHUNK };
        if (this.world.awaiting(space, rect)) continue;
        const distance = (cx - midX) ** 2 + (cy - midY) ** 2;
        if (!best || distance < best.distance) best = { cx, cy, distance };
      }
    }
    if (best) this.chunks.set(`${space}/${best.cx}/${best.cy}`, this.build(space, best.cx, best.cy));
    return best !== null;
  }

  build(space, cx, cy) {
    const { world, scale } = this;
    const between = world.spaces[space].between;
    const picture = document.createElement('canvas');
    picture.width = CHUNK * scale;
    picture.height = CHUNK * scale;
    const ctx = picture.getContext('2d');
    const things = [];
    // Which floors lie on a tile: a grid's own, or the between's.
    const floors = (x, y) => {
      const found = world.at(space, x, y);
      if (found) return found.cell.ground;
      return between ? [between.ground] : [];
    };
    for (let row = 0; row < CHUNK; row += 1) {
      for (let column = 0; column < CHUNK; column += 1) {
        const x = cx * CHUNK + column;
        const y = cy * CHUNK + row;
        for (const folder of floors(x, y)) {
          const same = {};
          for (const [side, [dx, dy]] of Object.entries(AROUND)) {
            same[side] = floors(x + dx, y + dy).includes(folder);
          }
          ctx.save();
          ctx.translate(column * scale, row * scale);
          ctx.beginPath();
          ctx.rect(0, 0, scale, scale);
          ctx.clip();
          ctx.scale(scale, scale);
          world.sprites.get(folder).def.draw(ctx, { x, y, same, chance: placeGenerator(x, y) });
          ctx.restore();
        }
        if (between && !world.at(space, x, y)) {
          const chance = placeGenerator(x, y, 7);
          things.push({
            sprite: world.sprites.get(between.thing),
            x: x + 0.5 + (chance() - 0.5) * 0.3,
            y: y + 0.92 + (chance() - 0.5) * 0.12,
            pose: { variant: placeSeed(x, y, 3) % world.sprites.get(between.thing).variants },
          });
        }
      }
    }
    for (const grid of world.grids(space)) {
      for (const thing of grid.things) {
        if (Math.floor(thing.x / CHUNK) === cx && Math.floor((thing.y - 0.001) / CHUNK) === cy) {
          things.push({ sprite: world.sprites.get(thing.folder), x: thing.x, y: thing.y, pose: {} });
        }
      }
    }
    things.sort((a, b) => a.y - b.y);
    return { cx, cy, picture, things };
  }

  // Stamp the chunks under the window. (left, top) is the window's top-left
  // corner in device pixels of the plane.
  draw(ctx, space, view, left, top) {
    const size = CHUNK * this.scale;
    for (let cy = Math.floor(view.y0 / CHUNK); cy <= Math.floor(view.y1 / CHUNK); cy += 1) {
      for (let cx = Math.floor(view.x0 / CHUNK); cx <= Math.floor(view.x1 / CHUNK); cx += 1) {
        const chunk = this.chunks.get(`${space}/${cx}/${cy}`);
        if (chunk) ctx.drawImage(chunk.picture, cx * size - left, cy * size - top);
      }
    }
  }

  // Everything that stands in or near `view`, for the frame to sort with the
  // characters. `reach` tiles are added around the window, because what
  // stands just outside may be tall enough to show.
  standing(space, view, reach = 3) {
    const all = [];
    for (let cy = Math.floor((view.y0 - reach) / CHUNK); cy <= Math.floor((view.y1 + reach) / CHUNK); cy += 1) {
      for (let cx = Math.floor((view.x0 - reach) / CHUNK); cx <= Math.floor((view.x1 + reach) / CHUNK); cx += 1) {
        const chunk = this.chunks.get(`${space}/${cx}/${cy}`);
        if (chunk) all.push(...chunk.things);
      }
    }
    return all;
  }
}
