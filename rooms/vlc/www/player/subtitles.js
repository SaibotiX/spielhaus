// rooms/vlc/www/player/subtitles.js — subtitles over the picture.
//
// A film's subtitles come from files beside it and from tracks inside it
// (the room lists both). The page shows one in either of two ways:
//
//   as text    the page fetches the subtitle's words and writes them over
//              the picture itself. The film plays on untouched, the words
//              can be marked and looked up like any text, and their size
//              and their moment can be changed while the film runs;
//   drawn      VLC draws the subtitle into the picture, as VLC shows it
//              (its own looks, its signs; and the only way for a subtitle
//              that is made of pictures). For that VLC has to convert the
//              picture, which begins the film anew at the same second.
//
// The words are text from a file that came from the internet: they are
// written as text, line by line, and never as markup.

import { api } from '../api.js';
import { el, fill } from '../ui/dom.js';

const POLL = 1500;           // ms between two looks at a track that is still being read
const STEP = 0.05;           // seconds one step of delay moves the subtitles

export class Subtitles {
  // layer: the element over the picture the words are written into;
  // time(): the film's second; changed(): what a panel shows has changed.
  constructor(layer, { time, changed }) {
    Object.assign(this, { layer, time, changed });
    this.top = el('div', { class: 'vl-words vl-words-top' });
    this.bottom = el('div', { class: 'vl-words' });
    layer.append(this.top, this.bottom);
    this.offered = [];           // the room's list for the film that is on
    this.id = '';
    this.number = null;          // which one is on, or null
    this.drawn = false;          // VLC draws it
    this.cues = [];              // [appears, goes, text, at the top], in order
    this.state = '';             // 'reading', 'ready', 'failed' or ''
    this.done = 0;
    this.delay = 0;              // seconds the words come later (negative: earlier)
    this.size = 100;             // per cent
    this.shown = '';
    this.turn = 0;
  }

  // Another film is on.
  film(info) {
    this.turn += 1;
    Object.assign(this, { offered: info.subtitles || [], id: info.id, number: null, drawn: false,
      cues: [], state: '', done: 0, delay: 0 });
    this.write();
  }

  setSize(percent) {
    this.size = Math.max(50, Math.min(300, percent));
    this.layer.style.fontSize = `${this.size}%`;
  }

  nudge(steps) {
    this.delay = Math.round((steps === 0 ? 0 : this.delay + steps * STEP) * 100) / 100;
    this.write();
    this.changed();
  }

  // Switch to subtitle `number` (null: none) shown as text. Answers the
  // subtitle VLC must stop drawing or begin to draw ({drawn}) when that
  // changes, else null: the caller tells the player.
  choose(number, drawn = false) {
    const offer = this.offered.find((one) => one.n === number) || null;
    const was = this.drawn ? this.offered.find((one) => one.n === this.number) : null;
    this.turn += 1;
    this.number = offer ? offer.n : null;
    this.drawn = Boolean(offer) && (drawn || offer.kind !== 'text');
    this.cues = [];
    this.state = '';
    this.done = 0;
    this.write();
    if (offer && !this.drawn) this.fetch(this.turn, 0);
    this.changed();
    const now = this.drawn ? offer : null;
    return was === now ? null : { drawn: now ? now.drawn : null };
  }

  // Fetch the words; a track inside a film is read beside the playing, so
  // the room is asked again for what it found meanwhile.
  async fetch(turn, since) {
    let told;
    try {
      told = await api.words(this.id, this.number, this.time(), since);
    } catch (error) {
      if (turn === this.turn) { this.state = 'failed'; this.changed(); }
      return;
    }
    if (turn !== this.turn) return;
    if (told.cues.length) {
      this.cues = this.cues.concat(told.cues).sort((a, b) => a[0] - b[0]);
    }
    this.state = told.state;
    this.done = told.done;
    this.changed();
    this.write();
    if (told.state === 'reading') setTimeout(() => this.fetch(turn, since + told.cues.length), POLL);
  }

  // Write the words that belong to this moment (called as the film runs).
  write() {
    const top = [];
    const bottom = [];
    if (this.number !== null && !this.drawn && this.cues.length) {
      const now = this.time() - this.delay;
      // the cues are in the order of their appearing: begin a little before now
      let low = 0;
      let high = this.cues.length;
      while (low < high) {
        const middle = (low + high) >> 1;
        if (this.cues[middle][0] <= now - 30) low = middle + 1; else high = middle;
      }
      for (let i = low; i < this.cues.length && this.cues[i][0] <= now; i += 1) {
        if (this.cues[i][1] > now) (this.cues[i][3] ? top : bottom).push(this.cues[i][2]);
      }
    }
    const shown = JSON.stringify([top, bottom]);
    if (shown === this.shown) return;
    this.shown = shown;
    for (const [node, lines] of [[this.top, top], [this.bottom, bottom]]) {
      fill(node, lines.map((line) => el('p', { class: 'vl-words-line', text: line })));
    }
  }
}
