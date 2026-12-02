// rooms/world/www/engine/rng.js — repeatable chance. The world must look the
// same every time it is drawn (a tree may not jump when its chunk is drawn
// again), and a game's rules must be testable, so nothing here reads
// Math.random: a generator is made from a seed, and a place gets its numbers
// from its own coordinates.

// A generator of numbers in [0, 1) from a 32-bit seed (mulberry32).
export function generator(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// A 32-bit number that belongs to the tile (x, y); `salt` gives one tile
// several independent numbers.
export function placeSeed(x, y, salt = 0) {
  let h = Math.imul(x | 0, 0x1f123bb5) ^ Math.imul(y | 0, 0x5f356495) ^ Math.imul(salt | 0, 0x2545f491);
  h = Math.imul(h ^ (h >>> 15), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return (h ^ (h >>> 16)) >>> 0;
}

// A generator for the tile (x, y).
export function placeGenerator(x, y, salt = 0) {
  return generator(placeSeed(x, y, salt));
}

// A whole number in [0, count) from a generator.
export function pick(next, count) {
  return Math.min(count - 1, Math.floor(next() * count));
}
