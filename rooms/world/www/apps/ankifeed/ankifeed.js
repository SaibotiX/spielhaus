// rooms/world/www/apps/ankifeed/ankifeed.js — Card Feed as the page holds it:
// which deck the feed runs on and what the player chose for it, what is
// known of the decks and of the notes on them, and the feed itself, made of
// its rules (feed.js) and its supply of cards (supply.js). The app's screens
// and its ribbon (app.js) show this and tell it what the player did; nothing
// here draws.
//
// The cards are the Anki room's. What the player chose is the room's
// (options: the deck, whether the AI rewrites the cards, the pace), and so
// is how far the feed has come in each deck and the notes on a deck: all of
// it is the same on every device. Whether the feed is out, and where it
// lies, is this browser's (the phone remembers its bodies).
//
// Notes ("a prompt for the deck", as the screen calls them) hold for a deck
// and for the decks inside it, unless one of those has notes of its own.

import { api as world } from '../../api.js';
import { room } from '../../rooms/anki.js';
import { feedApi } from './api.js';
import { fullName, listed, notesOf } from './decks.js';
import { Feed, PACES } from './feed.js';
import { Supply } from './supply.js';

const TEND_SECONDS = 1;      // how often the supply is looked after while the feed runs
const RETRY_SECONDS = 8;     // before a feed that could not begin tries again
const LOOK_SECONDS = 1.5;    // between two looks for notes that are on their way
const SAMPLE = { spots: 6, each: 2 };    // a sample for notes: so many places of the deck, so many cards from each

// Why there is no card to show, by the word the cards' room (or the supply)
// has for it.
const NO_CARDS = {
  login: 'You are not logged in to the Anki room in this browser. Card Feed on your phone has the way there.',
  down: 'The Anki room does not answer. It may be starting, or it is switched off.',
  missing: 'Anki itself has not been handed in to the Anki room yet.',
  busy: 'The Anki room is busy (it may be syncing). The feed goes on when it is done.',
  engine_down: 'Anki\'s engine is starting…',
  closed: 'The Anki room has its collection closed right now. The feed goes on when it is open again.',
  no_deck: 'The deck the feed ran on is gone. Choose another in Card Feed, on your phone.',
  empty: 'This deck has no cards.',
  wordless: 'None of this deck\'s cards has text on both sides, so there is nothing to show.',
};
const NO_CARDS_OTHER = 'The Anki room cannot be asked for cards right now.';
const NO_DECK = 'Choose a deck in Card Feed, on your phone, and the feed begins.';
const READING = 'Reading the deck…';
const AI_READING = 'The AI is reading the next cards…';
// Why the AI does not rewrite the cards right now; they are shown as they are.
const NO_AI = {
  ai_off: 'The AI is switched off in the phone\'s settings: the cards are shown as they are.',
  no_ai: 'The AI room cannot be reached right now: the cards are shown as they are.',
  no_login: 'The AI room is not logged in to Claude: the cards are shown as they are.',
  busy: 'The AI is busy with something else of the world: for now the cards are shown as they are.',
  unreachable: 'The room does not answer: the cards are shown as they are.',
};
const NO_AI_OTHER = 'The AI could not rewrite the last cards: they are shown as they are, and it is asked again shortly.';
const NO_NOTES = 'The AI could not write a prompt for this deck this time. Try again.';
const NO_SAMPLE = 'None of this deck\'s cards has text on both sides, so there is nothing to write a prompt from.';

export class CardFeed {
  // state: the server's answer to /world/api/state (its options are kept up
  // to date here); anki: the cards' room (rooms/anki.js); api: this room's
  // calls for the feed (api.js); setOptions(values): stores options and
  // answers {options}; clock(): seconds that only go forward; sleep(
  // seconds): a promise that is kept after so long.
  constructor(state, { anki = room, api = feedApi, setOptions = world.setOptions,
    clock = () => performance.now() / 1000,
    sleep = (seconds) => new Promise((done) => { setTimeout(done, seconds * 1000); }) } = {}) {
    Object.assign(this, { state, anki, api, setOptions, clock, sleep });
    this.decks = null;           // the decks of the cards' room (decks.js); null until it said
    this.trouble = '';           // why it could not say, the last time ('' when it could)
    this.known = false;          // whether this room said how far the feed has come, and the notes
    this.places = new Map();     // a deck -> how far the feed has come in it
    this.guides = new Map();     // a deck -> {deck, guide, made}: the notes on it
    this.writing = new Set();    // the decks whose notes are being written
    this.note = '';              // what went wrong with the last notes, for the screen
    this.supply = null;          // the cards of the deck the feed runs on
    this.feed = null;            // and the feed made of them
    this.running = false;        // the feed is in sight
    this.since = 0;              // seconds since the supply was last looked after
    this.waking = null;          // the feed is being begun
    this.heard = new Set();
  }

  get deck() {
    return Number(this.state.options.ankifeed_deck) || 0;
  }

  // Whether the cards are rewritten: the feed's switch, and the world's.
  get ai() {
    return Boolean(this.state.options.ai && this.state.options.ankifeed_ai);
  }

  get pace() {
    return PACES[this.state.options.ankifeed_pace] || PACES.steady;
  }

  // heard() is called whenever something a screen shows may have changed.
  // Answers a function that ends the listening.
  watch(heard) {
    this.heard.add(heard);
    return () => this.heard.delete(heard);
  }

  tell() {
    for (const heard of this.heard) heard();
  }

  // Bring what is known up to date: how things stand in this room (once is
  // enough: only this page changes it) and which decks the cards' room has.
  // Never throws for a room that cannot be asked.
  async learn() {
    if (!this.known) {
      try {
        const said = await this.api.state();
        this.places = new Map(said.places.map((place) => [place.deck, place.position]));
        this.guides = new Map(said.guides.map((guide) => [guide.deck, guide]));
        this.known = true;
      } catch (error) {
        if (!error.sentence) throw error;
      }
    }
    try {
      this.decks = listed((await this.anki.decks()).decks);
      this.trouble = '';
    } catch (error) {
      if (!error.code) throw error;
      this.trouble = error.code;
    }
    this.tell();
  }

  // What the chosen deck is called in full ('' while that is not known).
  get deckName() {
    return this.decks ? fullName(this.decks, this.deck) : '';
  }

  // The deck whose notes hold for `deck`: itself, or the nearest deck it
  // lies in that has some; 0 for none.
  notesFor(deck) {
    return this.decks ? notesOf(this.decks, deck, (id) => this.guides.has(id)) : 0;
  }

  // Store what the player chose ({name: value}, the room's options) and let
  // the feed follow. A refusal is thrown with its sentence.
  async choose(options) {
    const deck = this.deck;
    this.state.options = (await this.setOptions(options)).options;
    if (this.deck !== deck) this.begin();
    this.follow();
    this.tell();
  }

  // Let the feed follow what is chosen now, wherever it was chosen (the
  // world's own switch for the AI is on another screen): the pace of what is
  // shown next, and whether the cards that come next are rewritten.
  follow() {
    if (!this.feed) return;
    this.feed.pace = this.pace;
    if (this.supply.ai.on !== this.ai) this.restock();
  }

  // The feed came into sight: it runs from here on.
  start() {
    this.running = true;
    if (!this.feed) this.wake();
  }

  // It left sight: it rests, and the room is told how far it has come.
  stop() {
    this.running = false;
    this.keep();
  }

  // Tell the room now how far the feed has come (`last`: the page is being
  // closed).
  keep(last = false) {
    if (!this.supply) return;
    this.places.set(this.supply.deck, this.supply.position);
    this.supply.tell(true, last);
  }

  // Begin the feed once everything it needs is known. One at a time.
  wake() {
    if (!this.waking) {
      this.waking = this.learn().then(() => this.begin()).finally(() => { this.waking = null; });
    }
    return this.waking;
  }

  // Begin the feed on the chosen deck, where it last stood in it. Without a
  // deck, or while the decks are not known, there is no feed: says() tells.
  begin() {
    this.keep();
    this.supply = null;
    this.feed = null;
    if (this.deck === 0 || !this.decks || !this.known || !this.decks.by.has(this.deck)) return;
    this.supply = this.stock(this.places.get(this.deck) || 0);
    this.feed = new Feed({ take: () => this.supply.take(), pace: this.pace });
    this.since = TEND_SECONDS;       // looked after at the next step
  }

  stock(at) {
    return new Supply({ anki: this.anki, api: this.api, deck: this.deck, at, ai: this.ai,
      notes: (deck) => this.notesFor(deck), clock: this.clock });
  }

  // The supply is made anew where the feed stands (the AI was switched, or
  // the notes changed): what is shown stays, and what comes next is fetched
  // as it is wanted now.
  restock() {
    this.keep();
    this.supply = this.stock(this.supply.position);
    this.since = TEND_SECONDS;
  }

  // `seconds` have passed while the feed is in sight. Answers what the feed
  // answers (feed.js): 'question', 'answer', 'wait' or ''.
  step(seconds) {
    this.since += seconds;
    if (!this.feed) {
      // What may mend by itself is tried again (a room that was down, a
      // login that was missing); a deck that is not chosen, or is gone, is
      // the player's to choose.
      const mends = this.deck !== 0 && (this.trouble || !this.decks || !this.known);
      if (mends && this.since >= RETRY_SECONDS) {
        this.since = 0;
        this.wake();
      }
      return '';
    }
    const what = this.feed.step(seconds);
    if (what || this.since >= TEND_SECONDS) {
      this.since = 0;
      this.follow();
      this.supply.tend().then(() => this.tell());
    }
    return what;
  }

  // The player wants the next thing at once.
  on() {
    if (!this.feed) return '';
    const what = this.feed.on();
    this.supply.tend().then(() => this.tell());
    return what;
  }

  hold(held) {
    if (this.feed) this.feed.hold(held);
  }

  // What the feed shows (feed.js: {card, pair, of, side, text}), or null.
  get shown() {
    return this.feed ? this.feed.shown : null;
  }

  get share() {
    return this.feed ? this.feed.share : 0;
  }

  // What to say while no card is shown: one sentence.
  says() {
    if (this.deck === 0) return NO_DECK;
    if (this.cardsTrouble) return this.cardsSays();
    if (this.decks && !this.decks.by.has(this.deck)) return NO_CARDS.no_deck;
    if (!this.supply) return READING;
    return this.supply.ai.on && this.supply.queue.length > 0 ? AI_READING : READING;
  }

  // Why the cards could not be had, as the cards' room's word ('' when they
  // can): a screen offers the way to that room's login for 'login'. Once
  // the feed runs, what its supply met last is what counts.
  get cardsTrouble() {
    return this.supply ? this.supply.trouble : this.trouble;
  }

  // The same in a sentence ('' when they can be had).
  cardsSays() {
    const trouble = this.cardsTrouble;
    return trouble ? NO_CARDS[trouble] || NO_CARDS_OTHER : '';
  }

  // Why the AI does not rewrite the cards right now: a sentence, or '' when
  // it does or is not asked to.
  aiSays() {
    const trouble = this.supply && this.supply.ai.on ? this.supply.ai.trouble : '';
    return trouble ? NO_AI[trouble] || NO_AI_OTHER : '';
  }

  // Where the feed stands: {at: the place of the card that comes next, from
  // 1; total}, or null while that is not known.
  get standing() {
    if (!this.supply || !this.supply.total) return null;
    return { at: this.supply.position + 1, total: this.supply.total };
  }

  // A sample of `deck` for its notes: a few cards from each of several
  // places, spread over the deck.
  async sample(deck) {
    const first = await this.anki.deck(deck, 0);
    const spots = new Set(Array.from({ length: SAMPLE.spots }, (_, part) => Math.floor((part * first.total) / SAMPLE.spots)));
    const cards = new Map();
    for (const spot of spots) {
      const page = spot === 0 ? first : await this.anki.deck(deck, spot);
      const worded = page.cards.filter((card) => card.question && card.answer && !cards.has(card.card));
      for (const card of worded.slice(0, SAMPLE.each)) cards.set(card.card, { question: card.question, answer: card.answer });
    }
    return [...cards.values()];
  }

  // Have the AI write notes on `deck` from a sample of its cards, in place
  // of those it has. Answers when they are there, or when it is clear that
  // none will come (`note` then says why).
  async writeNotes(deck) {
    if (this.writing.has(deck)) return;
    this.writing.add(deck);
    this.note = '';
    this.tell();
    try {
      const cards = await this.sample(deck);
      if (cards.length === 0) {
        this.note = NO_SAMPLE;
        return;
      }
      await this.api.askGuide(deck, cards);
      let now = { asking: 'asking' };
      while (now.asking === 'asking') {
        await this.sleep(LOOK_SECONDS);
        now = await this.api.guide(deck);
      }
      if (now.asking === 'failed' || !now.guide) this.note = NO_NOTES;
      await this.renew();
    } catch (error) {
      if (!error.sentence && !error.code) throw error;
      this.note = error.sentence || NO_CARDS[error.code] || NO_CARDS_OTHER;
    } finally {
      this.writing.delete(deck);
      this.tell();
    }
  }

  // `deck` goes back to the standard instructions.
  async dropNotes(deck) {
    this.note = '';
    try {
      await this.api.dropGuide(deck);
      await this.renew();
    } catch (error) {
      if (!error.sentence) throw error;
      this.note = error.sentence;
    }
    this.tell();
  }

  // The notes changed: read them again, and let the cards that come next be
  // rewritten by them.
  async renew() {
    this.known = false;
    await this.learn();
    if (this.supply) this.restock();
  }
}
