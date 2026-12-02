// rooms/world/www/games/vocabulary/duel.js — one duel as it runs: which card
// the player has, what an answer does, when the other side answers, and when
// it is over. It shows nothing itself (the view does) and reaches the server
// only through `send`, so a whole duel can be played in a test.
//
// The player never waits. A card is answered and the next one is there; more
// cards are asked of the server in the background while a few are still in
// hand, and should the server be slow or have none left, cards already
// answered come round again. A missed card comes back a few cards later.
// Cards made from what the player told the opponent arrive later than the
// book's and are put at the front, or the duel would be over before they
// are reached.

import { Opponent } from './opponent.js';
import { begin, opponentAnswered, playerAnswered, verdict } from './rules.js';

const KEEP_IN_HAND = 4;      // ask for more when fewer cards than this wait
const ASK_FOR = 6;           // cards asked for at a time
const AGAIN_AFTER = 3;       // a missed card comes back after this many others
const GIVE_UP_AFTER = 3;     // failed askings in a row before no more are tried

// The same card with its choices in another order.
function reshuffled(card, chance) {
  const order = card.choices.map((choice, index) => [chance(), index]).sort((a, b) => a[0] - b[0]);
  return { ...card, choices: order.map(([, index]) => card.choices[index]),
    answer: order.findIndex(([, index]) => index === card.answer) };
}

export class Duel {
  // cards: the first cards; level: a LEVELS entry; chance: numbers in
  // [0, 1); view: {card, answered, share, opponent, say}; send(answers,
  // want): tells the server what was answered and asks for `want` more
  // cards, answering a promise of {cards, remark}.
  constructor({ cards, level, chance, view, send }) {
    Object.assign(this, { level, chance, view, send });
    this.state = begin();
    this.opponent = new Opponent(level, chance);
    this.waiting = [...cards];
    this.answered = [];        // cards already answered, to come round again
    this.unsent = [];          // answers the server has not heard of
    this.card = null;
    this.cardSeconds = 0;
    this.seconds = 0;
    this.asking = false;
    this.failures = 0;
    this.empty = false;        // the server has no more cards
    this.result = null;
    this.over = new Promise((resolve) => { this.finish = resolve; });
  }

  begin() {
    this.view.share(this.state.share);
    this.deal();
  }

  deal() {
    if (this.waiting.length > 0) {
      this.card = this.waiting.shift();
    } else {
      // nothing in hand: an earlier card again, but not the one just answered
      const pool = this.answered.length > 1 ? this.answered.slice(0, -1) : this.answered;
      this.card = reshuffled(pool[Math.floor(this.chance() * pool.length)], this.chance);
    }
    this.cardSeconds = 0;
    this.view.card(this.card);
    this.restock();
  }

  restock() {
    if (this.asking || this.empty || this.waiting.length >= KEEP_IN_HAND) return;
    this.asking = true;
    const answers = this.unsent.splice(0);
    this.send(answers, ASK_FOR).then(({ cards, remark }) => {
      this.failures = 0;
      this.empty = cards.length === 0;
      const told = cards.filter((card) => card.source === 'talk');
      this.waiting.unshift(...told);
      this.waiting.push(...cards.filter((card) => card.source !== 'talk'));
      if (remark) this.view.say(remark);
    }).catch(() => {
      // the duel goes on with the cards it has; the answers are sent again
      this.unsent.unshift(...answers);
      this.failures += 1;
      this.empty = this.failures >= GIVE_UP_AFTER;
    }).finally(() => { this.asking = false; });
  }

  // The player picked the choice `index` of the card in hand.
  choose(index) {
    if (this.result || !this.card) return;
    const card = this.card;
    const right = index === card.answer;
    this.state = playerAnswered(this.state, this.level, right, this.cardSeconds);
    this.unsent.push({ key: card.key, kind: card.kind, right, ms: Math.round(this.cardSeconds * 1000) });
    this.view.answered(card, index, right);
    this.view.share(this.state.share);
    if (!this.answered.some((seen) => seen.id === card.id)) this.answered.push(card);
    if (!right) {
      this.waiting.splice(Math.min(AGAIN_AFTER, this.waiting.length), 0, reshuffled(card, this.chance));
    }
    if (!this.judge()) this.deal();
  }

  // `seconds` have passed.
  tick(seconds) {
    if (this.result) return;
    this.seconds += seconds;
    this.cardSeconds += seconds;
    const answer = this.opponent.tick(seconds);
    if (!answer) return;
    this.state = opponentAnswered(this.state, this.level, answer.right);
    this.view.opponent(answer.right);
    this.view.share(this.state.share);
    this.judge();
  }

  judge() {
    const outcome = verdict(this.state);
    if (!outcome) return false;
    this.result = { won: outcome === 'won', seconds: this.seconds, right: this.state.right,
      wrong: this.state.wrong, unsent: this.unsent.splice(0) };
    this.finish(this.result);
    return true;
  }
}
