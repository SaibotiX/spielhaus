// rooms/world/www/apps/ankifeed/feed.js — the feed's rules: what it shows
// when. One card after the other; of a card its pairs, one after the other;
// of a pair first the question and then, after as long as reading it once
// and thinking about it for a moment takes, the answer, which stays as long
// as reading it takes. Nobody has to do anything, and nothing is answered:
// it only goes on.
//
// Nothing here draws or fetches, and time is handed in, so a whole deck can
// be played in a test. Where the cards come from is supply.js's business.

const READ = 14;             // letters a second, for somebody who is in no hurry
const SETTLE = 1.2;          // seconds the eye needs to find a new line
const THINK = 1.6;           // seconds a question is thought about before its answer comes
const QUESTION = { least: 3.5, most: 12 };   // seconds a question stays, at the steady pace
const ANSWER = { least: 2.5, most: 10 };     // and an answer
// How long a side stays, against the steady pace: what the player chooses.
export const PACES = { calm: 1.5, steady: 1, quick: 0.7 };

// a character that is read as a word or a syllable, not as a letter
const WIDE = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u;

// Whether `text` is written in such characters (a learner's page shows it
// in the font made for them).
export function wide(text) {
  return WIDE.test(text);
}

// How much there is to read in `text`, in letters: a wide character takes
// as long as three.
export function weight(text) {
  let letters = 0;
  for (const char of text) letters += WIDE.test(char) ? 3 : 1;
  return letters;
}

// How long each side of `pair` stays, in seconds: {question, answer}.
export function lingers(pair, pace = 1) {
  const stay = (text, more, { least, most }) => Math.min(most, Math.max(least, SETTLE + weight(text) / READ + more)) * pace;
  return { question: stay(pair.question, THINK, QUESTION), answer: stay(pair.answer, 0, ANSWER) };
}

export class Feed {
  // take(): the next card to show, {card, pairs: [{question, answer}, …]}
  // with one pair at least, or null while none is ready; pace: one of PACES'
  // numbers.
  constructor({ take, pace = 1 }) {
    Object.assign(this, { take, pace });
    this.card = null;            // the card that is shown
    this.pair = 0;               // which of its pairs
    this.side = null;            // 'question', 'answer', or null while it waits for a card
    this.left = 0;               // seconds this side still stays
    this.whole = 0;              // of so many
    this.held = false;           // the player holds it: time stands still
  }

  // What is shown: {card, pair: which of the card's pairs (from 0), of: how
  // many it has, side, text}, or null while it waits.
  get shown() {
    if (this.side === null) return null;
    return { card: this.card.card, pair: this.pair, of: this.card.pairs.length, side: this.side,
      text: this.card.pairs[this.pair][this.side] };
  }

  // How much of this side's time is gone, from 0 to 1.
  get share() {
    return this.side === null || this.whole <= 0 ? 0 : 1 - Math.max(0, this.left) / this.whole;
  }

  // `seconds` have passed. Answers what came: 'question' (a new question),
  // 'answer' (the answer to the question that was shown), 'wait' (nothing is
  // ready to be shown), or '' (what is shown stays).
  step(seconds) {
    if (this.side === null) return this.next();
    if (this.held) return '';
    this.left -= seconds;
    return this.left > 0 ? '' : this.on();
  }

  // Go on at once, as if this side's time were up. Answers what step() does.
  on() {
    if (this.side === 'question') return this.show('answer');
    if (this.side === 'answer' && this.pair + 1 < this.card.pairs.length) {
      this.pair += 1;
      return this.show('question');
    }
    return this.next();
  }

  // The player holds the feed (true), or let it go.
  hold(held) {
    this.held = held;
  }

  next() {
    const waiting = this.side === null;
    const card = this.take();
    if (!card) {
      this.card = null;
      this.side = null;
      return waiting ? '' : 'wait';
    }
    this.card = card;
    this.pair = 0;
    return this.show('question');
  }

  show(side) {
    this.side = side;
    this.left = lingers(this.card.pairs[this.pair], this.pace)[side];
    this.whole = this.left;
    return side;
  }
}
