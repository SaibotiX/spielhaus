// rooms/world/www/apps/ankifeed/ribbon.js — the feed as it is seen: one line
// in the ribbon that lies beside the phone (phone/forms/ribbon.js), under
// whatever the player is doing. A question stands there; after a few
// seconds the ribbon turns over, as a card is turned over, and its other
// side has the answer; then the line makes way for the next question. A
// thin line at the ribbon's foot shows how much of a side's time is gone.
//
// The ribbon has no buttons. A tap on it goes on at once; while it is held,
// or while the mouse rests on it, it waits. It is dragged where it is
// wanted, made wider by an end and dragged over an edge to be rid of it, as
// every body of the phone is (phone/body.js). What it shows is Card Feed's to
// say (ankifeed.js); the glass is as high as the line needs.

import { el } from '../../ui/dom.js';
import { wide } from './feed.js';

const TICK_SECONDS = 0.1;    // how often the feed is asked what it shows
const ROOM = 14;             // CSS pixels of glass left free above and below the line, together

// Build the feed's view into `view` (phone/beside.js says what that is).
// ankifeed: the feed as the page holds it. Answers what a view may answer.
export function feedRibbon(view, ankifeed) {
  const line = el('p', { class: 'wd-feed-line' });
  const gone = el('span', { class: 'wd-feed-gone' });
  view.body.classList.add('wd-feed');
  view.body.append(line, el('div', { class: 'wd-feed-time', 'aria-hidden': 'true' }, [gone]));
  let timer = null;
  let before = 0;
  let said = null;             // the text that stands in the line
  const hand = { rests: false, holds: false };     // the mouse rests on it; a press holds it

  const fit = () => view.ask(line.offsetHeight + ROOM);
  // Put into the line what the feed shows now: a side of a card, or, while
  // there is none, a sentence that says why.
  const write = () => {
    const shown = ankifeed.shown;
    said = shown ? shown.text : ankifeed.says();
    line.textContent = said;
    if (shown && wide(said)) line.lang = 'ja';
    else line.removeAttribute('lang');
    view.body.classList.toggle('wd-feed-answer', Boolean(shown) && shown.side === 'answer');
    view.body.classList.toggle('wd-feed-says', !shown);
    fit();
  };
  // Something new came: an answer turns the ribbon over, anything else
  // takes the place of the line.
  const arrive = (what) => {
    if (what === 'answer') {
      view.turn(write);
      return;
    }
    write();
    line.classList.remove('wd-feed-in');
    line.getBoundingClientRect();        // the next line comes in anew, even right after the last
    line.classList.add('wd-feed-in');
  };
  const tick = () => {
    const now = performance.now() / 1000;
    const seconds = Math.min(now - before, 1);       // a page that slept does not run through a deck on waking
    before = now;
    if (document.hidden) return;
    const what = ankifeed.step(seconds);
    if (what) arrive(what);
    else if (!ankifeed.shown && ankifeed.says() !== said) write();
    gone.style.transform = `scaleX(${ankifeed.share.toFixed(3)})`;
  };
  const held = () => {
    const now = hand.rests || hand.holds;
    ankifeed.hold(now);
    view.body.classList.toggle('wd-feed-held', now);
  };
  view.body.addEventListener('pointerenter', (event) => {
    hand.rests = event.pointerType === 'mouse';
    held();
  });
  view.body.addEventListener('pointerleave', () => {
    hand.rests = false;
    held();
  });
  // the glass follows the line when the ribbon is made wider or narrower
  new ResizeObserver(fit).observe(view.body);

  return {
    show() {
      before = performance.now() / 1000;
      ankifeed.start();
      write();
      timer = setInterval(tick, TICK_SECONDS * 1000);
    },
    hide() {
      clearInterval(timer);
      hand.rests = false;
      hand.holds = false;
      held();
      ankifeed.stop();
    },
    tap() {
      const what = ankifeed.on();
      if (what) arrive(what);
    },
    hold(holds) {
      hand.holds = holds;
      held();
    },
  };
}
