// rooms/world/www/apps/ankifeed/supply.js — where the feed's cards come
// from: one deck of the cards' room, read through in its own order from the
// first card to the last, and then from the first again. The cards are read
// a page at a time, a few ahead of the one that is shown, so the feed never
// stops for the next one. Nothing is answered in the cards' room: reading a
// card counts as nothing there.
//
// Where the player lets the AI rewrite the cards, the room is asked for the
// pairs of the cards that come next (app/ankifeed): those it has kept are
// there at once, the others it has made a few at a time, and the supply
// looks again until they came. A card whose pairs do not come is shown as
// it is: at once when the AI cannot be asked, and after a wait when it is
// only slow (the cards after it then do not wait again, until pairs come).
// The feed goes on whatever happens. A card the AI found nothing to ask on (the
// name of a picture) is passed over. Once every card of a deck has its
// pairs, the AI is asked nothing more.
//
// A card without text on one of its sides (a picture, a sound) cannot be
// shown here and is passed over. How far the feed has come is told to the
// room now and then, so that it goes on from there on every device.
//
// The cards' room and this room are reached only through what is handed in,
// and so is the clock: a whole deck can be played in a test.

const AHEAD = 10;            // cards kept ready beyond the one that is shown
const PAGES = 4;             // pages read in one go at most (a deck of pictures has few cards to show)
const LOOK_SECONDS = 1.5;    // between two looks for pairs that are on their way
const TROUBLE_SECONDS = 8;   // before a room that could not be asked is asked again
const PATIENCE = 20;         // seconds the feed waits for a card's pairs before it shows the card as it is
const TELL_EVERY = 5;        // cards after which the room is told how far the feed has come

export class Supply {
  // anki: {deck(deck, from)}, the cards' room (rooms/anki.js); api: {pairs(
  // deck, cards), place(deck, position, last)}, this room (api.js); deck:
  // the deck's number; at: the place in it the feed begins at; ai: whether
  // its cards are rewritten; notes(deck): the deck whose notes hold for a
  // card that lies in `deck` (0: none); clock(): seconds that only go
  // forward.
  constructor({ anki, api, deck, at = 0, ai = false, notes = () => 0, clock }) {
    Object.assign(this, { anki, api, deck, notes, clock });
    this.position = at;          // the place of the card that is given next
    this.total = null;           // how many cards the deck has; null until the cards' room said
    this.queue = [];             // the cards that come next, each with its place: {index, card, deck, question, answer}
    this.reach = at;             // the place the next page is read from
    this.barren = 0;             // cards in a row that had no text
    this.trouble = '';           // why no card can be had: the cards' room's word, 'empty' or 'wordless'; '' when one can
    this.wait = 0;               // the cards' room is not asked again before this moment
    this.pairs = new Map();      // a card's number -> what the AI made of it: {pairs, skip}
    this.passed = 0;             // cards in a row that were passed over at the AI's word
    // the AI's part: whether it is used, whether it is at work on what is
    // missing, why it is not ('' when it is), and when to look again
    this.ai = { on: ai, asking: false, trouble: '', wait: 0 };
    this.since = null;           // since when the next card waits for its pairs
    this.hurried = false;        // a card's pairs were waited for in vain: none is waited for until some come
    this.untold = 0;             // cards given since the room was last told
    this.tending = null;         // the tending under way, if any
  }

  // Bring what the feed needs next: cards from the cards' room, their pairs
  // from this room, and word of how far the feed has come to this room. One
  // at a time: whoever asks while one is under way gets that one's end.
  // Never throws for a room that cannot be asked: `trouble` says so instead.
  tend() {
    if (!this.tending) {
      this.tending = (async () => {
        await this.fill();
        await this.rewrite();
        await this.tell();
      })().finally(() => { this.tending = null; });
    }
    return this.tending;
  }

  // Read pages of the deck until enough cards are ready (a few pages at
  // most: the next tending reads on).
  async fill() {
    for (let pages = 0; pages < PAGES && this.queue.length <= AHEAD && this.clock() >= this.wait; pages += 1) {
      let page;
      try {
        page = await this.anki.deck(this.deck, this.reach);
      } catch (error) {
        if (!error.code) throw error;
        this.stall(error.code);
        return;
      }
      if (!page || !Array.isArray(page.cards) || typeof page.total !== 'number') {
        this.stall('refused');
        return;
      }
      this.total = page.total;
      if (this.position >= page.total) this.position = 0;
      if (page.total === 0 || (page.cards.length === 0 && this.reach === 0)) {
        this.stall('empty');
        return;
      }
      if (page.cards.length === 0) {
        this.reach = 0;              // the deck is through (or shorter than it was): from the start again
        continue;
      }
      page.cards.forEach((card, offset) => {
        if (card.question && card.answer) {
          this.queue.push({ index: this.reach + offset, card: card.card, deck: card.deck, question: card.question, answer: card.answer });
          this.barren = 0;
        } else {
          this.barren += 1;
        }
      });
      this.reach += page.cards.length;
      if (this.reach >= page.total) this.reach = 0;
      if (this.barren >= page.total) {
        this.stall('wordless');
        return;
      }
      this.trouble = '';
    }
  }

  // No card can be had, for now: say why, and leave the cards' room alone
  // for a while.
  stall(trouble) {
    this.trouble = trouble;
    this.wait = this.clock() + TROUBLE_SECONDS;
  }

  // Ask this room for the pairs of the cards that come next.
  async rewrite() {
    const { ai } = this;
    if (!ai.on || this.clock() < ai.wait) return;
    const needy = this.queue.slice(0, AHEAD).filter((card) => !this.pairs.has(card.card));
    if (needy.length === 0) {
      ai.asking = false;
      return;
    }
    // one question is made by one deck's notes: the cards that share the first one's
    const deck = this.notes(needy[0].deck);
    const cards = new Map();
    for (const card of needy) {
      if (this.notes(card.deck) === deck) cards.set(card.card, { card: card.card, question: card.question, answer: card.answer });
    }
    let answer;
    try {
      answer = await this.api.pairs(deck, [...cards.values()]);
    } catch (error) {
      if (!error.sentence) throw error;
      Object.assign(ai, { asking: false, trouble: 'unreachable', wait: this.clock() + TROUBLE_SECONDS });
      return;
    }
    for (const { card, pairs, skip } of answer.cards) this.pairs.set(card, { pairs, skip: skip === true });
    if (answer.cards.length > 0) this.hurried = false;
    const pause = answer.asking ? LOOK_SECONDS : TROUBLE_SECONDS;
    Object.assign(ai, { asking: answer.asking, trouble: answer.trouble,
      wait: answer.asking || answer.trouble ? this.clock() + pause : 0 });
  }

  // Tell this room how far the feed has come: every few cards, or `now`
  // (the feed is put away). `last`: the page is being closed, and the word
  // is to outlive it.
  async tell(now = false, last = false) {
    if (this.untold === 0 || (!now && this.untold < TELL_EVERY)) return;
    const untold = this.untold;
    this.untold = 0;
    try {
      await this.api.place(this.deck, this.position, last);
    } catch (error) {
      if (!error.sentence) throw error;
      this.untold += untold;          // told at the next chance
    }
  }

  // The next card to show: {card, pairs: [{question, answer}, …]}, or null
  // while none is ready. A card that was given is the feed's: the one after
  // it is next.
  take() {
    for (;;) {
      const head = this.queue[0];
      if (!head) return null;
      const own = [{ question: head.question, answer: head.answer }];
      let pairs = own;
      let skipped = false;
      if (this.ai.on) {
        const made = this.pairs.get(head.card);
        if (made) {
          if (made.pairs.length > 0) pairs = made.pairs;
          // Passed over at the AI's word; but a deck of which it passed over
          // every card in a row is shown as it is, or nothing would ever come.
          else skipped = made.skip && !(this.total && this.passed >= this.total);
        } else if (!this.ai.trouble && !this.hurried) {
          // its pairs are on their way, or about to be asked for: wait, but not for ever
          if (this.since === null) this.since = this.clock();
          if (this.clock() - this.since < PATIENCE) return null;
          this.hurried = true;
        }
      }
      this.since = null;
      this.queue.shift();
      if (!this.queue.some((card) => card.card === head.card)) this.pairs.delete(head.card);
      this.position = this.total ? (head.index + 1) % this.total : 0;
      this.untold += 1;
      if (!skipped) {
        if (pairs !== own) this.passed = 0;
        return { card: head.card, pairs };
      }
      this.passed += 1;
    }
  }
}
