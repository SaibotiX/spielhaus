// rooms/world/www/plans/plot/plot.js — the life of one planting tile, as
// rules alone: it is empty until something is planted, the plant grows with
// the place's clock, stops when it is thirsty until it is watered, and is
// ripe when it is fully grown; harvesting leaves the tile empty again.
//
// A crop (crops/<name>/options.js) says how long it grows and when it gets
// thirsty; a place may quicken or slow it (`pace`). Nothing here depends on
// chance or on the time of day, and a ripe plant waits: nothing is ever
// lost by coming late. Everything is kept in `state`, which the page
// remembers.

export const EMPTY = 'empty';
export const GROWING = 'growing';
export const RIPE = 'ripe';

export class Plot {
  // crop: {grow: seconds from seed to ripe, thirsts: the shares of its
  // growth at which it wants water, in rising order, harvest: how many a
  // ripe plant gives}; state: {stage, grown, watered, thirsty} or {}.
  constructor(crop, state, pace = 1) {
    Object.assign(this, { crop, state, pace });
    if (![EMPTY, GROWING, RIPE].includes(state.stage) || !(state.grown >= 0)) this.clear();
  }

  clear() {
    Object.assign(this.state, { stage: EMPTY, grown: 0, watered: 0, thirsty: false });
  }

  get empty() {
    return this.state.stage === EMPTY;
  }

  get thirsty() {
    return this.state.thirsty;
  }

  // What can be done here now: 'plant', 'water', 'harvest', or '' while the
  // plant only needs time.
  get task() {
    const { stage, thirsty } = this.state;
    if (stage === EMPTY) return 'plant';
    if (stage === RIPE) return 'harvest';
    return thirsty ? 'water' : '';
  }

  step(seconds) {
    const { state, crop } = this;
    if (state.stage !== GROWING || state.thirsty) return;
    state.grown += seconds * this.pace;
    const mark = crop.thirsts[state.watered];      // the next share at which it wants water
    if (mark !== undefined && state.grown >= mark * crop.grow) {
      state.grown = mark * crop.grow;
      state.thirsty = true;
    } else if (state.grown >= crop.grow) {
      state.grown = crop.grow;
      state.stage = RIPE;
    }
  }

  plant() {
    if (this.state.stage !== EMPTY) return;
    this.clear();
    this.state.stage = GROWING;
  }

  water() {
    if (!this.state.thirsty) return;
    this.state.thirsty = false;
    this.state.watered += 1;
  }

  // Take the ripe plant; answers how many it gave (0 when nothing was ripe).
  harvest() {
    if (this.state.stage !== RIPE) return 0;
    this.clear();
    return this.crop.harvest;
  }

  // Which of a crop's `frames` pictures shows it now: the first is the
  // seed, the last the ripe plant, the ones between how far it has grown.
  frame(frames) {
    if (this.state.stage === RIPE) return frames - 1;
    return Math.min(frames - 2, Math.floor((this.state.grown / this.crop.grow) * (frames - 1)));
  }
}
