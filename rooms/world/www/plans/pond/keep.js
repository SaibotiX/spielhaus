// rooms/world/www/plans/pond/keep.js — a pond as the page holds it: what the
// room last said of it (its koi, its tree's brooches, the old trees that
// stand planted out, how the day stands) and how it is brought level with
// the cards the player answered.
//
// Everything of a pond is kept by the room (app/pond), so it is the same on
// every device; nothing of it is remembered in this browser. The page's
// part is to carry the news: it asks the feature the pond is fed by which
// cards were answered, and tells the room, which counts them and answers
// what happened (a koi came, one left for the tree, one was lost).
//
// Two ways of asking. Catching up asks for everything the room wants to
// hear of again (the days that are still open, and a few before: cards
// answered on another device arrive late, and the room knows a card it was
// told before). Following asks only for what came after the newest card
// the room knows: that is what is done every few seconds while cards are
// being answered. Neither ever throws for a room that cannot be asked: the
// pond then stays as it was last known.
//
// It reaches the room and the cards only through what it is handed, so a
// whole day of cards can be played in a test.

import { dayWords } from '../../ui/dates.js';

const ROUNDS = 40;           // parts one levelling fetches at most (the next one goes on)

export class Keep {
  // api: the room's calls for this pond (api.js); source(): the feature
  // that says which cards were answered ({studied(ask)}), or null.
  constructor({ api, source }) {
    Object.assign(this, { api, source });
    this.state = null;         // as the room last said; null until it did
    this.heard = true;         // whether the cards could be asked for the last time
    this.watchers = new Set();
    this.levelling = null;     // the levelling under way, if any
  }

  // listener(events, state) is called whenever the room said something new.
  watch(listener) {
    this.watchers.add(listener);
    return () => this.watchers.delete(listener);
  }

  take(state, events = []) {
    this.state = state;
    for (const listener of this.watchers) listener(events, state);
  }

  // What must not stop the walk: a room that cannot be reached (it answers
  // with a sentence) and cards that cannot be asked for (a code).
  static expected(error) {
    return Boolean(error && (error.sentence || error.code));
  }

  // Ask the room how the pond stands. Answers whether it said.
  async fetch() {
    try {
      this.take(await this.api.state());
      return true;
    } catch (error) {
      if (!Keep.expected(error)) throw error;
      return false;
    }
  }

  // Bring the room level with the cards. One at a time: whoever asks while
  // one is under way gets that one's end. Answers the events it brought.
  level(catchUp = true) {
    if (!this.levelling) {
      this.levelling = this.run(catchUp).finally(() => { this.levelling = null; });
    }
    return this.levelling;
  }

  async run(catchUp) {
    const events = [];
    if (!this.state && !(await this.fetch())) return events;
    const source = this.source();
    if (!source) return events;
    // a room that knows no card yet is never asked for "everything after none"
    let ask = catchUp || !this.state.after ? { ...this.state.ask } : { after: this.state.after };
    try {
      for (let round = 0; round < ROUNDS; round += 1) {
        const answer = await source.studied(ask);
        this.heard = true;
        // nothing new, and the day is the one the room knows: nothing to tell
        if (answer.reviews.length === 0 && answer.today === this.state.today) break;
        const told = await this.api.tell({ today: answer.today, reviews: answer.reviews, more: answer.more === true });
        events.push(...told.events);
        this.take(told.state, told.events);
        if (!answer.more || answer.reviews.length === 0) break;
        ask = { ...ask, after: answer.reviews[answer.reviews.length - 1].id };
      }
    } catch (error) {
      if (!Keep.expected(error)) throw error;
      if (!error.sentence) this.heard = false;       // the cards could not be asked for
    }
    return events;
  }

  // The pages of the pond's book, a part at a time (the room's answers).
  trees(before) {
    return this.api.trees(before);
  }

  lost(before) {
    return this.api.lost(before);
  }

  // Plant the old tree `tree` so many tiles from the standing one, or take
  // it back into the book. A refusal is thrown with its sentence.
  async plant(tree, dx, dy) {
    this.take(await this.api.plant(tree, dx, dy));
  }

  async takeBack(tree) {
    this.take(await this.api.takeBack(tree));
  }
}

// What happened, in a sentence or two for the player. events: what the room
// answered (app/pond/rules.py); word(kind): what a kind of koi is called;
// daily: how many cards the pond asks of a day.
export function news(events, word, daily) {
  const of = (what) => events.filter((event) => event.what === what);
  const [came, hung, archived, lost] = ['came', 'hung', 'archived', 'lost'].map(of);
  const lines = [];
  if (came.length === 1) lines.push(`A koi came to the pond: a ${word(came[0].kind)}.`);
  else if (came.length > 1) lines.push(`${came.length} koi came to the pond.`);
  if (hung.length === 1) lines.push(`The pond was full: its oldest koi, a ${word(hung[0].kind)}, hangs on the tree now.`);
  else if (hung.length > 1) lines.push(`${hung.length} of the oldest koi hang on the tree now.`);
  if (archived.length === 1) lines.push('The tree was full: it is in the book now, and a young one grows.');
  else if (archived.length > 1) lines.push(`${archived.length} full trees are in the book now.`);
  if (lost.length === 1) lines.push(`The pond lost its rarest koi, a ${word(lost[0].kind)}: ${dayWords(lost[0].day)} ended with fewer than ${daily} cards.`);
  else if (lost.length > 1) lines.push(`The pond lost ${lost.length} koi: as many days ended with fewer than ${daily} cards.`);
  return lines.join(' ');
}

// How the day stands, in a few words: for the strip over the cards and for
// the pond's own window. state: as the room said; each, daily: the pond's
// numbers.
export function standing(state, each, daily) {
  if (!state) return '';
  const next = `${state.pending} of ${each} cards for the next koi`;
  if (daily <= 0 || !state.today) return next;
  return state.done >= daily ? `${next} · today's ${daily} are done` : `${next} · today ${state.done} of ${daily}`;
}
