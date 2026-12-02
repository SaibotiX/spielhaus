// rooms/world/www/games/vocabulary/opponent.js — how the other side of a
// duel plays. It has cards of its own that nobody sees: every few seconds it
// has answered one, right or wrong, as its level says. Its chance comes from
// a generator handed in, so a duel can be replayed in a test.

export class Opponent {
  // level: a LEVELS entry; chance: a function answering numbers in [0, 1).
  constructor(level, chance) {
    this.plays = level.opponent;
    this.chance = chance;
    this.wait = this.pause();
  }

  pause() {
    const [least, most] = this.plays.seconds;
    return least + this.chance() * (most - least);
  }

  // Let `seconds` pass. Answers null, or {right} when a card was answered.
  tick(seconds) {
    this.wait -= seconds;
    if (this.wait > 0) return null;
    this.wait += this.pause();
    return { right: this.chance() < this.plays.accuracy };
  }
}
