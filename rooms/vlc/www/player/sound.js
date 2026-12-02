// rooms/vlc/www/player/sound.js — the equalizer: ten bands and a pre-
// amplifier, with VLC's own presets.
//
// The presets and the bands' frequencies are VLC's (presets.js, from VLC's
// modules/audio_filter/equalizer_presets.h, LGPL-2.1-or-later): the same
// names and the same numbers as in VLC's "Audio effects" window. VLC counts
// its pre-amplifier so that 12 dB lets the sound through unchanged; here
// that is 0 dB, so 12 is taken off every preset's value.
//
// The sound is shaped in the browser (its Web Audio), on what the element
// plays whichever way the film takes: nothing is converted for it, and a
// slider is heard at once. The path through the equalizer is laid when it
// is first switched on, by the visitor's own click (a browser lets a page
// shape sound only after one), and stays; switched off, every band stands
// at zero.
//
// The path is asked for as one for playing, not for the shortest delay: a
// browser then moves the sound in larger lots, and a busy moment of the
// machine (a large picture being decoded) is not heard as a stutter. A
// slider is still heard within a few hundredths of a second, and a value is
// moved to, not jumped to, so that dragging a slider does not crackle.

import { BANDS, PRESETS } from './presets.js';

export const RANGE = 20;     // dB a band or the pre-amplifier goes up and down
const UNITY = 12;            // VLC's pre-amplifier value that changes nothing
const WIDTH = 1.2;           // how narrow a band is (its Q)
const GLIDE = 0.02;          // seconds a value takes to move to where it was set

const within = (value) => Math.max(-RANGE, Math.min(RANGE, Number(value) || 0));

export class Equalizer {
  // video: the element whose sound is shaped; kept: what was set before
  // ({on, preset, bands, preamp}), or nothing.
  constructor(video, kept = {}) {
    this.video = video;
    this.on = false;             // a page may not begin with it on: it needs the visitor's click
    this.preset = PRESETS[kept.preset] ? kept.preset : 'flat';
    this.bands = Array.isArray(kept.bands) && kept.bands.length === BANDS.length ? kept.bands.map(within)
      : PRESETS[this.preset][2].slice();
    this.preamp = within(kept.preamp === undefined ? PRESETS[this.preset][1] - UNITY : kept.preamp);
    this.filters = null;
    this.gain = null;
    this.context = null;
    this.broken = false;         // this browser shapes no sound
  }

  // What is worth remembering.
  get kept() {
    return { preset: this.preset, bands: this.bands, preamp: this.preamp };
  }

  // Lay the path the sound takes; false where the browser has none.
  lay() {
    if (this.filters) return true;
    const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (!Context) { this.broken = true; return false; }
    try {
      try {
        this.context = new Context({ latencyHint: 'playback' });
      } catch (error) {
        this.context = new Context();            // a browser that knows no such wish
      }
      const source = this.context.createMediaElementSource(this.video);
      this.gain = this.context.createGain();
      this.filters = BANDS.map((frequency) => {
        const filter = this.context.createBiquadFilter();
        filter.type = 'peaking';
        filter.frequency.value = frequency;
        filter.Q.value = WIDTH;
        return filter;
      });
      [source, this.gain, ...this.filters, this.context.destination]
        .reduce((from, to) => { from.connect(to); return to; });
    } catch (error) {
      this.broken = true;
      return false;
    }
    return true;
  }

  apply() {
    if (!this.filters) return;
    const now = this.context.currentTime;
    const move = (param, value) => {
      if (param.setTargetAtTime) param.setTargetAtTime(value, now, GLIDE); else param.value = value;
    };
    this.filters.forEach((filter, band) => move(filter.gain, this.on ? this.bands[band] : 0));
    move(this.gain.gain, this.on ? 10 ** (this.preamp / 20) : 1);
  }

  // Switch it on or off; answers whether it is on now.
  turn(on) {
    if (on && !this.lay()) return false;
    this.on = on;
    if (this.context && this.context.state === 'suspended') this.context.resume().catch(() => {});
    this.apply();
    return this.on;
  }

  choose(preset) {
    if (!PRESETS[preset]) return;
    this.preset = preset;
    this.bands = PRESETS[preset][2].slice();
    this.preamp = PRESETS[preset][1] - UNITY;
    this.apply();
  }

  setBand(band, value) {
    this.bands[band] = within(value);
    this.apply();
  }

  setPreamp(value) {
    this.preamp = within(value);
    this.apply();
  }

  // A browser stops a page's sound path when it lies idle; a key or a tap
  // wakes it again.
  wake() {
    if (this.context && this.context.state === 'suspended') this.context.resume().catch(() => {});
  }
}
