// rooms/world/www/plans/screen/popup.js — the film's own window: while the
// window on the world cannot hold the screen, what the screen shows is shown
// here instead, in the top left corner, half the window wide and half the
// window high (a quarter of it). It is a picture only: it takes no key and
// no tap, so the player walks on under it.

import { el } from '../../ui/dom.js';
import { drawPicture } from './picture.js';

const SHARP = 2;             // device pixels per CSS pixel at most

export class Popup {
  // layer: where it goes; it lies under everything else there (the game's
  // buttons, its windows, the dark of a door).
  constructor(layer) {
    this.canvas = el('canvas', { class: 'wd-pip', hidden: true,
      'aria-label': 'The film, while its screen is out of sight' });
    this.ctx = this.canvas.getContext('2d');
    layer.prepend(this.canvas);
  }

  get shown() {
    return !this.canvas.hidden;
  }

  // Draw what `showing` shows.
  show(showing) {
    const { canvas } = this;
    canvas.hidden = false;
    const ratio = Math.min(globalThis.devicePixelRatio || 1, SHARP);
    const width = Math.round(canvas.clientWidth * ratio);
    const height = Math.round(canvas.clientHeight * ratio);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    drawPicture(this.ctx, { x: 0, y: 0, width, height }, showing);
  }

  hide() {
    this.canvas.hidden = true;
  }

  remove() {
    this.canvas.remove();
  }
}
