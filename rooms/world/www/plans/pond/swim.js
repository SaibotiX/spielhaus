// rooms/world/www/plans/pond/swim.js — how the koi of a pond swim, as rules
// alone: where the water is, how one koi finds its way in it, and which koi
// are in it at all.
//
// A koi wanders: it changes its mind every few seconds (a little to one
// side, quicker, slower, a rest), feels ahead for the shore and turns away
// from it in good time, and keeps off the others. It never leaves the
// water: a step that would is not taken. Where a koi swims is nobody's to
// remember: each visit they are somewhere else, each led by chance of its
// own (seeded by its number, so a test knows where it goes).

import { generator } from '../../engine/rng.js';

const ROOM = 0.45;           // tiles a koi's middle keeps from the shore
const FEEL = 1.2;            // tiles ahead at which it feels for the shore
const SIDE = 0.75;           // radians to each side at which it feels, too
const PACE = { slow: 0.3, fast: 0.75, rest: 0.06 };    // tiles per second
const TURN = 2.2;            // radians per second, at most
const APART = 1.1;           // tiles two koi keep between their middles
const ARRIVE_SECONDS = 1.6;  // a koi fades in over this long, and out again
const RIM = 0.14;            // tiles of a shore tile that are bank, not water (water/sprite.js draws it so)
const AROUND = [[1, 0], [0.7, 0.7], [0, 1], [-0.7, 0.7], [-1, 0], [-0.7, -0.7], [0, -1], [0.7, -0.7]];

// The smaller turn from the angle `from` to the angle `to`.
function turnTo(from, to) {
  return Math.atan2(Math.sin(to - from), Math.cos(to - from));
}

export class Water {
  // tiles: [{x, y}], the tiles that are water
  constructor(tiles) {
    this.tiles = tiles;
    this.wetTiles = new Set(tiles.map(({ x, y }) => `${x},${y}`));
    this.top = Math.min(...tiles.map((tile) => tile.y));
    this.middle = {
      x: tiles.reduce((sum, tile) => sum + tile.x + 0.5, 0) / tiles.length,
      y: tiles.reduce((sum, tile) => sum + tile.y + 0.5, 0) / tiles.length,
    };
  }

  wet(x, y) {
    return this.wetTiles.has(`${Math.floor(x)},${Math.floor(y)}`);
  }

  // Is everything within `radius` of (x, y) water?
  room(x, y, radius = ROOM) {
    return this.wet(x, y) && AROUND.every(([dx, dy]) => this.wet(x + dx * radius, y + dy * radius));
  }

  // A spot with room around it, drawn with chance(), as far from the spots
  // `taken` ([{x, y}]) as a few tries find one; the middle of a tile where
  // the pond is too narrow for any.
  spot(chance, taken = []) {
    let best = null;
    for (let tries = 0; tries < 60; tries += 1) {
      const tile = this.tiles[Math.min(this.tiles.length - 1, Math.floor(chance() * this.tiles.length))];
      const x = tile.x + chance();
      const y = tile.y + chance();
      if (!this.room(x, y)) continue;
      const free = Math.min(Infinity, ...taken.map((other) => Math.hypot(other.x - x, other.y - y)));
      if (!best || free > best.free) best = { x, y, free };
      if (free >= APART * 1.5) break;
    }
    if (best) return { x: best.x, y: best.y };
    const tile = this.tiles[Math.min(this.tiles.length - 1, Math.floor(chance() * this.tiles.length))];
    return { x: tile.x + 0.5, y: tile.y + 0.5 };
  }

  // The water itself, without its banks: one rectangle per tile, {x0, y0,
  // x1, y1}. What lies outside them is under the bank.
  basin() {
    return this.tiles.map(({ x, y }) => ({
      x0: x + (this.wet(x - 1, y) ? 0 : RIM), y0: y + (this.wet(x, y - 1) ? 0 : RIM),
      x1: x + 1 - (this.wet(x + 1, y) ? 0 : RIM), y1: y + 1 - (this.wet(x, y + 1) ? 0 : RIM),
    }));
  }
}

export class Swimmer {
  // koi: {id, kind, ...} as the room lists it; seed: what its chance grows
  // from; others: the swimmers that are there already
  constructor(koi, water, seed, others = []) {
    this.koi = koi;
    this.chance = generator(seed);
    Object.assign(this, water.spot(this.chance, others));
    this.heading = this.chance() * Math.PI * 2;
    this.speed = PACE.slow;
    this.turning = 0;          // radians per second, as it turns now
    this.wish = { turn: 0, speed: PACE.slow };
    this.until = 0;            // seconds until it changes its mind
    this.swum = 0;             // tiles swum: what its body waves by
    this.shown = 0;            // 0 unseen to 1 fully there
    this.leaving = false;
  }

  // One step of the place's clock. others: every swimmer of the pond.
  step(seconds, water, others) {
    this.shown = Math.max(0, Math.min(1, this.shown + (this.leaving ? -1 : 1) * seconds / ARRIVE_SECONDS));
    this.until -= seconds;
    if (this.until <= 0) {
      const mood = this.chance();
      this.wish = { turn: (this.chance() * 2 - 1) * 0.8,
        speed: mood < 0.14 ? PACE.rest : PACE.slow + this.chance() * (PACE.fast - PACE.slow) };
      this.until = 1.5 + this.chance() * 3.5;
    }
    let steer = this.wish.turn;
    const blocked = (angle) => !water.room(this.x + Math.cos(this.heading + angle) * FEEL,
      this.y + Math.sin(this.heading + angle) * FEEL, ROOM * 0.6);
    const [ahead, one, other] = [blocked(0), blocked(-SIDE), blocked(SIDE)];
    if (one && !other) steer = TURN;
    else if (other && !one) steer = -TURN;
    else if (ahead || one) {
      // the shore all round, or straight ahead: back toward the pond's middle
      const home = turnTo(this.heading, Math.atan2(water.middle.y - this.y, water.middle.x - this.x));
      steer = (home < 0 ? -1 : 1) * TURN;
    }
    for (const fish of others) {
      const distance = Math.hypot(fish.x - this.x, fish.y - this.y);
      if (fish === this || distance >= APART || distance === 0) continue;
      const away = turnTo(this.heading, Math.atan2(this.y - fish.y, this.x - fish.x));
      steer += (away < 0 ? -1 : 1) * (APART - distance) * 4;
    }
    this.turning += (Math.max(-TURN, Math.min(TURN, steer)) - this.turning) * (1 - Math.exp(-5 * seconds));
    this.heading += this.turning * seconds;
    this.speed += (this.wish.speed - this.speed) * (1 - Math.exp(-1.5 * seconds));
    const dx = Math.cos(this.heading) * this.speed * seconds;
    const dy = Math.sin(this.heading) * this.speed * seconds;
    const from = { x: this.x, y: this.y };
    if (water.room(this.x + dx, this.y + dy)) {
      this.x += dx;
      this.y += dy;
    } else if (water.room(this.x + dx, this.y)) this.x += dx;      // along the shore
    else if (water.room(this.x, this.y + dy)) this.y += dy;
    this.swum += Math.hypot(this.x - from.x, this.y - from.y) + seconds * 0.05;    // its tail never rests quite
  }
}

// The koi that are in a pond's water right now.
export class Shoal {
  // seed: a number of the pond's own, so that two ponds do not swim alike
  constructor(water, seed = 0) {
    this.water = water;
    this.seed = seed;
    this.swimmers = new Map();   // a koi's number -> its Swimmer
  }

  // The room said which koi the pond holds: new ones arrive, missing ones leave.
  hold(kois) {
    const numbers = new Set(kois.map((koi) => koi.id));
    for (const koi of kois) {
      if (!this.swimmers.has(koi.id)) {
        this.swimmers.set(koi.id, new Swimmer(koi, this.water, (this.seed ^ Math.imul(koi.id, 0x9e3779b1)) >>> 0,
          [...this.swimmers.values()]));
      }
    }
    for (const [number, swimmer] of this.swimmers) if (!numbers.has(number)) swimmer.leaving = true;
  }

  step(seconds) {
    const all = [...this.swimmers.values()];
    for (const swimmer of all) swimmer.step(seconds, this.water, all);
    for (const [number, swimmer] of this.swimmers) {
      if (swimmer.leaving && swimmer.shown === 0) this.swimmers.delete(number);
    }
  }
}
