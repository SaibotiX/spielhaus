// rooms/vlc/www/player/controls.js — the strip of controls under the
// picture: where the film stands and how long it is, the slider through
// it, and the buttons. It shows and asks; what a button does is the
// stage's business (player/stage.js), which is told by `act(name, value)`.

import { clock, el, fill } from '../ui/dom.js';
import { icon } from '../ui/icons.js';

const FINE = 1000;           // steps of the slider through the film

function button(sign, label, onclick, extra = '') {
  return el('button', { class: `vl-key ${extra}`, type: 'button', title: label, 'aria-label': label, onclick }, [icon(sign)]);
}

export class Controls {
  // act(name, value): the visitor asked for 'toggle', 'seek' (a second),
  // 'skip' (seconds), 'next', 'previous', 'volume' (0 to 1), 'mute',
  // 'panel' (its name), 'full' or 'beside'.
  constructor({ video, player, act }) {
    Object.assign(this, { video, player, act, holding: false });
    this.stands = el('span', { class: 'vl-clock', text: '0:00' });
    this.lasts = el('span', { class: 'vl-clock', text: '-:--' });
    this.slider = el('input', { class: 'vl-slider vl-through', type: 'range', min: 0, max: FINE, step: 1, value: 0,
      'aria-label': 'Where the film stands' });
    this.slider.addEventListener('input', () => {
      this.holding = true;
      this.stands.textContent = clock(this.second());
    });
    this.slider.addEventListener('change', () => {
      this.holding = false;
      act('seek', this.second());
    });
    this.toggle = button('play', 'Play (Space)', () => act('toggle'), 'vl-key-main');
    this.before = button('previous', 'The one before (P)', () => act('previous'));
    this.after = button('next', 'The next one (N)', () => act('next'));
    this.mute = button('volume', 'Mute (M)', () => act('mute'));
    this.loud = el('input', { class: 'vl-slider vl-loud', type: 'range', min: 0, max: 100, step: 1, value: 100,
      'aria-label': 'Volume' });
    this.loud.addEventListener('input', () => act('volume', Number(this.loud.value) / 100));
    this.full = button('full', 'Full screen (F)', () => act('full'));
    this.panels = ['subtitles', 'sound', 'picture', 'playing', 'about'].map((name) => {
      const labels = { subtitles: 'Subtitles (V)', sound: 'Sound and equalizer (B)', picture: 'Picture',
        playing: 'Speed and how it is played', about: 'About this file' };
      return [name, button(name, labels[name], () => act('panel', name))];
    });
    const beside = document.pictureInPictureEnabled
      ? button('beside', 'In a small window of its own', () => act('beside')) : null;
    this.root = el('div', { class: 'vl-controls' }, [
      el('div', { class: 'vl-controls-line' }, [this.stands, this.slider, this.lasts]),
      el('div', { class: 'vl-controls-keys' }, [
        this.before,
        button('back', 'Ten seconds back (Left)', () => act('skip', -10)),
        this.toggle,
        button('forward', 'Ten seconds on (Right)', () => act('skip', 10)),
        this.after,
        el('span', { class: 'vl-volume' }, [this.mute, this.loud]),
        el('span', { class: 'vl-gap' }),
        ...this.panels.map(([, key]) => key),
        beside,
        this.full,
      ]),
    ]);
  }

  // The second the slider points at.
  second() {
    const length = this.player.length;
    return Number.isFinite(length) ? length * Number(this.slider.value) / FINE : 0;
  }

  // Show how things stand now.
  update({ hasNext, hasPrevious, panel, full }) {
    const { video, player } = this;
    const length = player.length;
    const time = Math.max(0, player.time);
    if (!this.holding) {
      this.stands.textContent = clock(time);
      this.slider.value = Number.isFinite(length) && length > 0 ? Math.round(FINE * time / length) : 0;
    }
    this.lasts.textContent = clock(length);
    // how far the film is fetched beyond where it stands, as a lighter stretch of the slider
    let ready = 0;
    for (let i = 0; i < video.buffered.length; i += 1) {
      if (video.buffered.start(i) <= video.currentTime + 0.5 && video.buffered.end(i) > ready) ready = video.buffered.end(i);
    }
    const shift = video.currentTime - time;
    this.slider.style.setProperty('--stands', `${Number.isFinite(length) && length > 0 ? 100 * time / length : 0}%`);
    this.slider.style.setProperty('--ready', `${Number.isFinite(length) && length > 0
      ? Math.min(100, 100 * Math.max(0, ready - shift) / length) : 0}%`);
    fill(this.toggle, [icon(video.paused ? 'play' : 'pause')]);
    fill(this.mute, [icon(video.muted || video.volume === 0 ? 'mute' : 'volume')]);
    if (document.activeElement !== this.loud) this.loud.value = Math.round(video.volume * 100);
    fill(this.full, [icon(full ? 'small' : 'full')]);
    this.before.disabled = !hasPrevious;
    this.after.disabled = !hasNext;
    for (const [name, key] of this.panels) key.classList.toggle('vl-key-on', name === panel);
  }
}
