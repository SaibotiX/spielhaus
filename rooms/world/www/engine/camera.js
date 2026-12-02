// rooms/world/www/engine/camera.js — where the window looks and how large a
// tile is on this screen.
//
// The scale is a whole number of device pixels per tile, and the window's
// corner is rounded to a whole device pixel each frame, so chunks meet
// without a seam and nothing shimmers. The camera does not jump to the
// player: it closes a fixed share of the distance per unit of time, which
// reads as smooth at any frame rate.

import { PIXEL_RATIO_MAX, TILE_MAX, TILE_MIN, VIEW_TILES } from './settings.js';

const FOLLOW_RATE = 9;   // per second: how eagerly the camera closes the gap

export class Camera {
  constructor() {
    this.x = 0;            // the middle of the window, in tiles: as drawn,
    this.y = 0;
    this.now = { x: 0, y: 0 };      // at the clock's last step,
    this.before = { x: 0, y: 0 };   // and at the step before
    this.scale = 48;       // device pixels per tile
    this.sharp = 1;        // device pixels per CSS pixel, as far as they are used
    this.width = 0;        // the window, in device pixels
    this.height = 0;
  }

  // The window is `width` x `height` CSS pixels on a screen of `ratio`
  // device pixels per CSS pixel. Answers the canvas size in device pixels.
  resize(width, height, ratio) {
    const sharp = Math.min(ratio, PIXEL_RATIO_MAX);
    const tile = Math.max(TILE_MIN, Math.min(TILE_MAX, Math.min(width, height) / VIEW_TILES));
    this.sharp = sharp;
    this.scale = Math.round(tile * sharp);
    this.width = Math.round(width * sharp);
    this.height = Math.round(height * sharp);
    return { width: this.width, height: this.height };
  }

  snap(x, y) {
    this.now = { x, y };
    this.before = { x, y };
    this.look(1);
  }

  // One step of the clock: close in on (x, y).
  follow(x, y, seconds) {
    const share = 1 - Math.exp(-FOLLOW_RATE * seconds);
    this.before = this.now;
    this.now = { x: this.now.x + (x - this.now.x) * share, y: this.now.y + (y - this.now.y) * share };
  }

  // Before a frame: look `part` of the way from the step before to the last.
  look(part) {
    this.x = this.before.x + (this.now.x - this.before.x) * part;
    this.y = this.before.y + (this.now.y - this.before.y) * part;
  }

  // The window's top-left corner in device pixels of the plane.
  corner() {
    return {
      left: Math.round(this.x * this.scale - this.width / 2),
      top: Math.round(this.y * this.scale - this.height / 2),
    };
  }

  // The window's size in tiles: {width, height}.
  tiles() {
    return { width: this.width / this.scale, height: this.height / this.scale };
  }

  // How many tiles `pixels` CSS pixels of the page are.
  tilesOf(pixels) {
    return (pixels * this.sharp) / this.scale;
  }

  // The tiles the window shows: {x0, y0, x1, y1}.
  view() {
    const halfWidth = this.width / this.scale / 2;
    const halfHeight = this.height / this.scale / 2;
    return { x0: this.x - halfWidth, y0: this.y - halfHeight, x1: this.x + halfWidth, y1: this.y + halfHeight };
  }
}
