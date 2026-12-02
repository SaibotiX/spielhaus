// rooms/world/www/engine/loop.js — the world's clock. The world moves in
// steps of a fixed length (STEP), however fast or unevenly the screen draws:
// a frame runs as many steps as the time since the last frame owes, then
// draws once, telling the picture how far into the next step it is so that
// movement is drawn between two steps instead of jumping from one to the
// next. After a pause (a hidden tab) at most MAX_STEPS are caught up; the
// rest of the time is dropped.

import { MAX_STEPS, STEP } from './settings.js';

// step(seconds) advances the world; draw(part) draws it, `part` in [0, 1)
// being how far the clock is into the next step.
export function run(step, draw) {
  let last = performance.now();
  let owed = 0;
  function frame(now) {
    owed += (now - last) / 1000;
    last = now;
    let steps = 0;
    while (owed >= STEP && steps < MAX_STEPS) {
      step(STEP);
      owed -= STEP;
      steps += 1;
    }
    if (owed >= STEP) owed = 0;
    draw(owed / STEP);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}
