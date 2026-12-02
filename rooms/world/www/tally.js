// rooms/world/www/tally.js — what the player did, counted: steps walked,
// things harvested. Whoever of the page sees something happen says so
// (count); the tally adds it up and tells the room now and then, which
// keeps the totals (app/game/stats.py). The phone's Stats app shows them.
//
// Which things are counted is the room's to say: it lists them, each with
// its name and its total, and a count for anything it does not list is
// dropped here. So a new number to keep is one line on the server and one
// call where the thing happens.
//
// A step is rarely a whole one: the tally keeps parts and tells the room
// whole numbers. What the room has not heard yet is shown on top of what it
// knows, so a number moves while one walks. When the page is closed, what
// is still open is sent on its way and taken as heard: a count is rather
// lost than told twice. Only while the room could not be reached is it kept
// in this browser instead, and told at the next visit.

import { api } from './api.js';
import { memory } from './memory.js';

export class Tally {
  // listing: [{id, label, value}], the room's stats as it last answered
  // them; send(counts, last): tells the room {id: whole number} and answers
  // {stats}; ask(): answers {stats}; store: {recall, remember}.
  constructor(listing, { send = api.count, ask = api.stats, store = memory('world.tally') } = {}) {
    Object.assign(this, { listing, send, ask, store });
    this.open = new Map(listing.map((stat) => [stat.id, 0]));   // what the room has not heard yet
    this.busy = false;         // a call to the room is under way
    this.deaf = false;         // the room could not be reached the last time
    const kept = store.recall();
    for (const id of this.open.keys()) if (kept[id] > 0) this.open.set(id, Number(kept[id]));
  }

  // Something countable happened: `amount` more of `id` (a part of one counts).
  count(id, amount = 1) {
    if (this.open.has(id) && amount > 0) this.open.set(id, this.open.get(id) + amount);
  }

  // The stats as they stand: [{id, label, value}], whole numbers.
  stats() {
    return this.listing.map(({ id, label, value }) => ({ id, label, value: value + Math.floor(this.open.get(id) || 0) }));
  }

  // What is open, as whole numbers: {id: number}, only what is at least one.
  whole() {
    const counts = {};
    for (const [id, amount] of this.open) if (amount >= 1) counts[id] = Math.floor(amount);
    return counts;
  }

  take(counts) {
    for (const [id, amount] of Object.entries(counts)) this.open.set(id, this.open.get(id) - amount);
  }

  // Bring the room and the tally level: tell it what is open, or, with
  // nothing to tell, ask how things stand. Never throws for a room that
  // does not answer: the counts wait.
  async level() {
    if (this.busy) return;
    this.busy = true;
    const counts = this.whole();
    const telling = Object.keys(counts).length > 0;
    try {
      const answer = telling ? await this.send(counts, false) : await this.ask();
      if (telling) this.take(counts);
      this.listing = answer.stats;
      this.deaf = false;
    } catch (error) {
      if (!error.sentence) throw error;
      this.deaf = true;
    } finally {
      this.busy = false;
    }
  }

  // Tell the room what is open, when there is something to tell.
  async tell() {
    if (Object.keys(this.whole()).length > 0) await this.level();
  }

  // The page is being closed: send what is open on its way, or keep it for
  // the next visit when the room did not answer lately.
  leave() {
    const counts = this.whole();
    if (!this.deaf && !this.busy && Object.keys(counts).length > 0) {
      this.take(counts);
      this.send(counts, true).catch(() => {});
    }
    this.store.remember(this.deaf ? Object.fromEntries(this.open) : {});
  }
}
