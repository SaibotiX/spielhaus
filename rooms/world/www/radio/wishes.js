// rooms/world/www/radio/wishes.js — a wish, in the page: what the listener
// typed goes to the room, and what the room makes of it reaches the radio.
//
// The room answers a wish at once and works on it beside the radio: first
// the AI chooses from the music of the house, then, when it had music
// fetched, songs keep arriving for a while. So the page looks after a wish
// now and then (often while the AI chooses, seldom while music is fetched)
// and hands the radio every song it has not handed over yet:
//   - the first songs are played at once: that is what was asked for;
//   - songs that arrive later join the wish's list when the radio still
//     plays it, and are played when it is on and the listener chose nothing
//     else meanwhile; otherwise they wait for a press of "Play what arrived".
// A radio that is off is never switched on by music that arrives late.
// One wish is followed at a time; a new one takes the place of the last. A
// wish under way is remembered in the browser, so a page that was reloaded
// goes on following it.

import { api } from '../api.js';
import { memory } from '../memory.js';

const ASKING_EVERY = 1.2;    // seconds between two looks while the AI chooses
const FETCHING_EVERY = 12;   // and while music is being fetched
const LOST = 'This wish could not be followed any longer.';

export class Wishes {
  // radio: the Radio; calls: {wish, wishNow, dropWish}; store: {recall,
  // remember}; later(act, seconds): runs act after a while and answers
  // something clear() takes back.
  constructor(radio, { calls = api, store = memory('world.radio.wish'),
    later = (act, seconds) => setTimeout(act, seconds * 1000), clear = (timer) => clearTimeout(timer) } = {}) {
    Object.assign(this, { radio, calls, store, later, clear });
    this.wish = null;          // {id, text, state, line, sentence, fetches, heard, chosen, waiting}
    this.timer = null;
  }

  // Is the wish still being worked on?
  get busy() {
    return this.wish !== null && (this.wish.state === 'asking' || this.wish.state === 'fetching');
  }

  // At the page's start: go on following the wish of the last visit.
  resume() {
    const kept = this.store.recall();
    if (typeof kept.id !== 'string' || !kept.id) return;
    this.wish = { id: kept.id, text: String(kept.text || ''), state: 'fetching', line: '', sentence: '',
      fetches: [], heard: Number(kept.heard) || 0, chosen: this.radio.chosen, waiting: [] };
    this.look();
  }

  // Make a wish. The one before is followed no longer.
  async ask(text) {
    this.forget();
    const wish = { id: '', text, state: 'asking', line: '', sentence: '', fetches: [], heard: 0,
      chosen: this.radio.chosen, waiting: [] };
    this.wish = wish;
    this.radio.tell('change');
    try {
      await this.take(wish, (await this.calls.wish(text)).wish);
    } catch (error) {
      if (this.wish === wish) this.end(error.sentence || LOST);
    }
  }

  // Stop following the wish and take it off the window.
  forget() {
    this.clear(this.timer);
    if (this.busy && this.wish.id) this.calls.dropWish(this.wish.id).catch(() => {});
    this.wish = null;
    this.store.remember({});
    this.radio.tell('change');
  }

  // Play the songs that arrived while other music was chosen.
  playWaiting() {
    const wish = this.wish;
    if (!wish || wish.waiting.length === 0) return;
    const songs = wish.waiting;
    wish.waiting = [];
    this.hand(wish, songs, true);
  }

  end(sentence) {
    this.clear(this.timer);
    Object.assign(this.wish, { state: 'failed', sentence });
    this.store.remember({});
    this.radio.tell('change');
  }

  async look() {
    const wish = this.wish;
    try {
      await this.take(wish, (await this.calls.wishNow(wish.id)).wish);
    } catch (error) {
      if (this.wish !== wish) return;
      // the room does not know it any more (404): over. No answer at all:
      // the connection is away for a moment, so look again later
      if (error.status === 404 || error.status === 401) this.end(error.sentence || LOST);
      else this.timer = this.later(() => this.look(), FETCHING_EVERY);
    }
  }

  // The room's answer about `wish`: note it, hand new songs to the radio,
  // and look again later while the room is still at work.
  async take(wish, view) {
    if (this.wish !== wish) return;
    const first = wish.state === 'asking';
    Object.assign(wish, { id: view.id, state: view.state, line: view.line, sentence: view.sentence,
      fetches: view.fetches.map((fetch) => fetch.sentence) });
    if (view.songs.length > wish.heard) {
      const ids = view.songs.slice(wish.heard);
      wish.heard = view.songs.length;
      await this.radio.load();           // what arrived is among the house's music now
      if (this.wish !== wish) return;
      this.hand(wish, this.radio.catalogue.withIds(ids), first);
    }
    this.store.remember(this.busy ? { id: wish.id, text: wish.text, heard: wish.heard } : {});
    this.radio.tell('change');
    if (this.busy) this.timer = this.later(() => this.look(), wish.state === 'asking' ? ASKING_EVERY : FETCHING_EVERY);
  }

  // Give songs of the wish to the radio. `now`: they are played whatever
  // the radio does (the wish was just made, or "Play what arrived" was pressed).
  hand(wish, songs, now) {
    const { radio } = this;
    if (songs.length === 0) return;
    if (radio.list.mark === wish.id) {
      radio.extend(songs);
      if (now) radio.turn(true);
    } else if (now || (radio.on && radio.chosen === wish.chosen)) {
      radio.play({ label: `Wish: ${wish.text}`, songs, mark: wish.id });
      wish.chosen = radio.chosen;
    } else {
      wish.waiting = [...wish.waiting, ...songs];
    }
  }
}
