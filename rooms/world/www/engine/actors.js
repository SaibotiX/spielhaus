// rooms/world/www/engine/actors.js — the ones that move: how a walker gets up
// to speed, turns, steps and stops, and how an animal wanders.
//
// Nobody moves at once: a walker's speed closes in on what is wanted, so a
// start and a stop are short glides instead of jerks. The picture's frame
// follows the ground actually covered, so feet never slide: a walker pressed
// against a wall stands still. Each walker remembers where it was one step
// ago; the picture is drawn between the two (pose).

import { move } from './collide.js';
import { generator } from './rng.js';

const EAGERNESS = 14;        // per second: how fast speed closes in on the wish
const STRIDE_TILES = 1.3;    // ground covered by one full cycle of frames
const STILL = 0.05;          // tiles per second below which a walker stands

export class Walker {
  // sprite: an actor's Sprite (its def.options gives speed and radius).
  constructor(sprite, x, y) {
    this.sprite = sprite;
    this.x = x;
    this.y = y;
    this.before = { x, y };
    this.speedX = 0;
    this.speedY = 0;
    this.facing = 0;
    this.covered = 0;
  }

  place(x, y, facing = this.facing) {
    Object.assign(this, { x, y, speedX: 0, speedY: 0, facing, covered: 0 });
    this.before = { x, y };
  }

  // One step of the clock. wish: {x, y} at most 1 long; solid(tx, ty) and
  // boxes: what cannot be walked through.
  step(seconds, wish, solid, boxes) {
    const { speed, radius } = this.sprite.def.options;
    const share = 1 - Math.exp(-EAGERNESS * seconds);
    this.speedX += (wish.x * speed - this.speedX) * share;
    this.speedY += (wish.y * speed - this.speedY) * share;
    if (Math.abs(wish.x) > Math.abs(wish.y)) this.facing = wish.x < 0 ? 1 : 2;
    else if (wish.y !== 0) this.facing = wish.y < 0 ? 3 : 0;
    this.before = { x: this.x, y: this.y };
    const spot = move(this.x, this.y, this.speedX * seconds, this.speedY * seconds, radius, solid, boxes);
    const covered = Math.hypot(spot.x - this.x, spot.y - this.y);
    this.x = spot.x;
    this.y = spot.y;
    if (covered / seconds < STILL && !wish.x && !wish.y) this.covered = 0;
    else this.covered += covered;
  }

  // What to draw `part` of the way from the last step to this one.
  pose(part) {
    const frames = this.sprite.frames;
    return {
      sprite: this.sprite,
      x: this.before.x + (this.x - this.before.x) * part,
      y: this.before.y + (this.y - this.before.y) * part,
      pose: { facing: this.facing, frame: Math.floor((this.covered / STRIDE_TILES) * frames) % frames },
    };
  }
}

// An animal that strolls around inside one grid: it picks a spot nearby,
// walks there, waits, and picks again. `seed` makes its life repeatable.
export class Wanderer {
  constructor(sprite, x, y, seed) {
    this.walker = new Walker(sprite, x, y);
    this.chance = generator(seed);
    this.goal = null;
    this.rest = this.chance() * 3;
    this.patience = 0;
  }

  step(seconds, solid) {
    const walker = this.walker;
    if (!this.goal) {
      this.rest -= seconds;
      if (this.rest <= 0) {
        const { roam } = walker.sprite.def.options;
        this.goal = { x: walker.x + (this.chance() * 2 - 1) * roam, y: walker.y + (this.chance() * 2 - 1) * roam };
        this.patience = 4;
      }
      walker.step(seconds, { x: 0, y: 0 }, solid, []);
      return;
    }
    const dx = this.goal.x - walker.x;
    const dy = this.goal.y - walker.y;
    const distance = Math.hypot(dx, dy);
    this.patience -= seconds;
    if (distance < 0.15 || this.patience <= 0) {
      this.goal = null;
      this.rest = 1 + this.chance() * 4;
      return;
    }
    walker.step(seconds, { x: dx / distance, y: dy / distance }, solid, []);
  }

  pose(part) {
    return this.walker.pose(part);
  }
}
