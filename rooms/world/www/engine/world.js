// rooms/world/www/engine/world.js — the world as the game holds it: which
// grids lie where (the server's atlas), which of them are fetched right now,
// and what is at a tile.
//
// The world has planes ("spaces"): the overworld, and one per room that is
// entered through a door. A plane is endless; what is no grid is "between":
// forest on the overworld (a floor and a tree per tile), nothing indoors.
// Between is never walkable, which is what keeps the player inside the grids.
//
// A grid is fetched when the window comes within LOAD_TILES of its outline
// and forgotten beyond DROP_TILES (engine/settings.js). Fetching happens
// beside the game: nothing waits for it, and when a grid arrives `arrived`
// tells the ground to draw that part again.
//
// A trail (the walked strip between two grids) is a grid like any other
// here, with one difference: nobody drew it. The server lays it from the
// map and sends its rows along with the atlas, so there is nothing to fetch.

import { readGrid } from './gridmap.js';
import { DROP_TILES, LOAD_TILES } from './settings.js';
import { loadSprite } from './sprites.js';

// How far apart two rectangles {x0, y0, x1, y1} are, in tiles (0: touching).
export function gap(a, b) {
  return Math.max(0, a.x0 - b.x1, b.x0 - a.x1, a.y0 - b.y1, b.y0 - a.y1);
}

// What of a thing cannot be walked through, when its foot stands at (x, y):
// its sprite's blocks ([{x, width, depth}], from the foot, in tiles) as
// rectangles {x0, y0, x1, y1}.
export function footprint(sprite, x, y) {
  return (sprite.def.blocks || []).map((block) => {
    const middle = x + block.x;
    return { x0: middle - block.width / 2, x1: middle + block.width / 2, y0: y - block.depth, y1: y };
  });
}

export class World {
  // atlas: {spaces: {name: {between: {ground, thing} | null}}, grids:
  // [{id, space, x, y, width, height, data?}]}. fetchGrid(id) answers a
  // grid.json; a grid that comes with its `data` (a trail) is never fetched.
  constructor(atlas, fetchGrid) {
    this.spaces = atlas.spaces;
    this.fetchGrid = fetchGrid;
    this.places = atlas.grids.map((place) => ({
      ...place,
      rect: { x0: place.x, y0: place.y, x1: place.x + place.width, y1: place.y + place.height },
      state: 'far',
      grid: null,
    }));
    this.sprites = new Map();      // folder -> Sprite, once fetched
    this.furnish = async () => {}; // (grid) fetch and build what stands in it, before it is ready
    this.arrived = () => {};       // (place) a grid's data is here
    this.dropped = () => {};       // (place) a grid is about to be forgotten
    this.failed = () => {};        // (place, error) a grid could not be fetched
  }

  async sprite(folder) {
    const sprite = await loadSprite(folder);
    this.sprites.set(folder, sprite);
    return sprite;
  }

  // Fetch what every tile of a plane may need: its between-sprites.
  async enter(space) {
    const between = this.spaces[space].between;
    if (between) await Promise.all([this.sprite(between.ground), this.sprite(between.thing)]);
  }

  place(id) {
    return this.places.find((place) => place.id === id);
  }

  // Fetch one grid now and wait for it (the start, and the far side of a door).
  async fetch(place) {
    if (place.state === 'ready') return place.grid;
    if (!place.loading) {
      place.state = 'loading';
      place.loading = Promise.resolve(place.data || this.fetchGrid(place.id))
        .then(async (data) => {
          const grid = readGrid(place.id, data, place);
          await Promise.all([...grid.folders].map((folder) => this.sprite(folder)));
          await this.furnish(grid);
          place.grid = grid;
          place.state = 'ready';
          this.arrived(place);
          return grid;
        })
        .catch((error) => {
          place.state = 'far';      // the next look tries again
          this.failed(place, error);
          throw error;
        })
        .finally(() => { place.loading = null; });
    }
    return place.loading;
  }

  // Keep the grids near `rect` (tiles of `space`) fetched; forget far ones.
  attend(space, rect) {
    for (const place of this.places) {
      if (place.space !== space) continue;
      const distance = gap(place.rect, rect);
      if (place.state === 'far' && distance <= LOAD_TILES) this.fetch(place).catch(() => {});
      else if (place.state === 'ready' && distance > DROP_TILES) {
        this.dropped(place);
        place.state = 'far';
        place.grid = null;
      }
    }
  }

  // True while a grid that overlaps `rect` is not there yet: its part of the
  // ground must not be drawn as forest in the meantime.
  awaiting(space, rect) {
    return this.places.some((place) => place.space === space && place.state !== 'ready'
      && rect.x1 > place.rect.x0 && rect.x0 < place.rect.x1
      && rect.y1 > place.rect.y0 && rect.y0 < place.rect.y1);
  }

  *grids(space) {
    for (const place of this.places) {
      if (place.space === space && place.state === 'ready') yield place.grid;
    }
  }

  // {grid, cell} for the tile (x, y), or null when it is between.
  at(space, x, y) {
    for (const grid of this.grids(space)) {
      const cell = grid.cell(x, y);
      if (cell) return { grid, cell };
    }
    return null;
  }

  // May nobody stand on the tile (x, y)?
  blocked(space, x, y) {
    const found = this.at(space, x, y);
    if (!found || found.cell.solid) return true;
    return found.cell.ground.some((folder) => this.sprites.get(folder).def.walk === false);
  }

  doorAt(space, x, y) {
    for (const grid of this.grids(space)) {
      const door = grid.doors.find((candidate) => candidate.x === x && candidate.y === y);
      if (door) return door;
    }
    return null;
  }

  // What blocks walking besides tiles: the footprints of things near (x, y).
  blocksNear(space, x, y, reach = 4) {
    const boxes = [];
    for (const grid of this.grids(space)) {
      for (const thing of grid.things) {
        if (Math.abs(thing.x - x) > reach || Math.abs(thing.y - y) > reach) continue;
        boxes.push(...footprint(this.sprites.get(thing.folder), thing.x, thing.y));
      }
    }
    return boxes;
  }
}
