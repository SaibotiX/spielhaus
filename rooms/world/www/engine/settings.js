// rooms/world/www/engine/settings.js — the numbers that decide how much of the
// world is held and drawn at once. One place, so that a bigger world is tuned
// here and nowhere else.
//
// The world is cut into ground chunks of CHUNK x CHUNK tiles, each drawn once
// into its own picture. Only the chunks in the window, plus a ring of
// KEEP_CHUNKS around it, exist at any time; one new chunk is drawn per frame,
// nearest first, so walking never waits for the ground. A grid's own data and
// sprites are fetched when its edge comes within LOAD_TILES of the window and
// are let go beyond DROP_TILES, which is far enough that turning around on
// the spot never fetches anything twice.

export const VIEW_TILES = 10;    // tiles that fit along the window's shorter side ...
export const TILE_MIN = 34;      // ... but a tile is never smaller than this (CSS pixels)
export const TILE_MAX = 72;      // ... and never larger
export const PIXEL_RATIO_MAX = 2; // sharper than this costs memory nobody sees
export const CHUNK = 4;          // tiles along a ground chunk's side: small, so a phone holds few pixels it does not show
export const KEEP_CHUNKS = 1;    // ring of drawn chunks kept around the window
export const LOAD_TILES = 28;    // fetch a grid when it is this near the window
export const DROP_TILES = 64;    // forget a grid when it is this far
export const STEP = 1 / 120;     // seconds of one step of the world's clock
export const MAX_STEPS = 8;      // steps caught up per frame after a pause
