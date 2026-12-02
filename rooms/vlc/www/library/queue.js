// rooms/vlc/www/library/queue.js — what is played, and what comes after it:
// the files of one folder in their order (the episodes of a season, the
// songs of an album), one of them the one that is on.
//
// It knows nothing of the page: it is told the files and answers which one
// is next. loop: 'none' (it ends after the last one), 'all' (after the
// last one comes the first) or 'one' (the same one again); mixed: the files
// come in an order drawn by lot, each once before any comes again.

export const LOOPS = ['none', 'all', 'one'];

export class Queue {
  // chance(): a number in [0, 1), for the lot; a test can hand in its own.
  constructor(chance = Math.random) {
    this.chance = chance;
    this.files = [];             // [{id, title, kind, ...}]
    this.at = -1;
    this.loop = 'none';
    this.mixed = false;
    this.order = [];             // the places of the files, in the order they are played
  }

  // Play `files` from the one at `at`.
  set(files, at = 0) {
    this.files = files.slice();
    this.at = files.length ? Math.min(Math.max(at, 0), files.length - 1) : -1;
    this.deal();
  }

  // Draw the order anew; the file that is on stays the first of it.
  deal() {
    const places = this.files.map((_, place) => place);
    if (this.mixed) {
      for (let i = places.length - 1; i > 0; i -= 1) {
        const j = Math.floor(this.chance() * (i + 1));
        [places[i], places[j]] = [places[j], places[i]];
      }
      const own = places.indexOf(this.at);
      if (own > 0) [places[0], places[own]] = [places[own], places[0]];
    }
    this.order = places;
  }

  setMixed(mixed) {
    this.mixed = mixed;
    this.deal();
  }

  get current() {
    return this.files[this.at] || null;
  }

  // The file `steps` further on in the order (1: the next, -1: the one
  // before), or null where the order ends. `ended`: the file that is on
  // played to its end, which is when 'one' gives the same one again.
  peek(steps, ended = false) {
    if (this.at < 0) return null;
    if (ended && this.loop === 'one') return this.at;
    let turn = this.order.indexOf(this.at) + steps;
    if (turn < 0 || turn >= this.order.length) {
      if (this.loop !== 'all' || this.order.length === 0) return null;
      turn = (turn + this.order.length) % this.order.length;
    }
    return this.order[turn];
  }

  // Go on by `steps`; the file that is on now, or null when there is none.
  move(steps, ended = false) {
    const place = this.peek(steps, ended);
    if (place === null) return null;
    this.at = place;
    return this.current;
  }

  has(steps) {
    return this.peek(steps) !== null;
  }
}
