// rooms/world/www/plans/container/supply.js — what a container holds, as
// rules alone: it is fed with things, each of which adds the same amount,
// up to what the container holds; and whatever runs on it draws from it
// until it is empty. The amount has no unit here: whoever draws decides
// what one of it is (a screen draws one for every second of film).
//
// Everything is kept in `state`, which the page remembers.

export class Supply {
  // holds: how much fits; each: how much one thing adds; start: what a new
  // container holds; state: {held} or {}.
  constructor({ holds, each, start = 0 }, state) {
    Object.assign(this, { holds, each, state });
    if (!(state.held >= 0)) state.held = Math.min(start, holds);
  }

  get held() {
    return this.state.held;
  }

  // How full it is, from 0 to 1.
  get share() {
    return Math.min(1, this.state.held / this.holds);
  }

  get empty() {
    return this.state.held <= 0;
  }

  // How many of `count` things it takes now: as many as it has room for,
  // the last of them even when only a part of it still fits.
  room(count) {
    return Math.max(0, Math.min(count, Math.ceil((this.holds - this.state.held) / this.each - 1e-9)));
  }

  // Feed it `count` things; answers how many it took.
  feed(count) {
    const taken = this.room(count);
    this.state.held = Math.min(this.holds, this.state.held + taken * this.each);
    return taken;
  }

  // Draw `amount` from it; answers how much there was to draw.
  draw(amount) {
    const drawn = Math.max(0, Math.min(amount, this.state.held));
    this.state.held -= drawn;
    return drawn;
  }
}
