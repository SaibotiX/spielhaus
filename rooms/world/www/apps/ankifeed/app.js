// rooms/world/www/apps/ankifeed/app.js — the phone's Card Feed: an endless
// feed of the player's flashcards, shown one after the other as a question
// and, a few seconds later, its answer. Nothing is answered and nothing is
// counted in Anki: it is there to be looked at, or not, like subtitles
// under whatever else is going on.
//
// The app is the thing itself, so all of it lies in this folder: Card Feed
// as the page holds it (ankifeed.js), its rules and its supply (feed.js,
// supply.js), its two screens (panel.js, chooser.js), and the feed's own
// view (ribbon.js), which lies beside the phone in a body of its own, the
// ribbon. The cards are the Anki room's (rooms/anki.js); what the AI makes
// of them is the room's (app/ankifeed).

import { ribbon } from '../../phone/forms/ribbon.js';
import { LINE } from '../../shapes/colors.js';
import { drawPolybar, polybar, trace } from '../../shapes/polybar.js';
import { el } from '../../ui/dom.js';
import { CardFeed } from './ankifeed.js';
import { chooser } from './chooser.js';
import { panel } from './panel.js';
import { feedRibbon } from './ribbon.js';

const CARD = ['#bfe3ff', '#6fb1e8', '#2f6fb0'];      // the blue of the frame cards are done at
const GLASS = '#1d2440';
const AI_USE = 'With its own switch on (Card Feed, on your phone), the cards the feed is about to show are sent to the AI, '
  + 'five at a time, to be rewritten as short pairs of a question and an answer; and when you ask for a prompt for a '
  + 'deck, a dozen of its cards. The pairs and the prompt are kept; the cards\' own text is not.';

// The app's own style sheet, fetched with the app.
document.head.append(el('link', { rel: 'stylesheet', href: new URL('./ankifeed.css', import.meta.url).href }));

// The app's sign: the ribbon itself, with a line on its glass.
function sign(ctx, { x, y, size }) {
  const top = y + size * 0.26;
  const bottom = y + size * 0.74;
  const cap = size * 0.2;
  const left = x - size * 0.08;
  const right = x + size * 1.08;
  const frame = polybar([[left, y + size / 2], [left + cap, top], [right - cap, top], [right, y + size / 2],
    [right - cap, bottom], [left + cap, bottom]], size * 0.13);
  trace(ctx, frame.outline);
  ctx.fillStyle = GLASS;
  ctx.fill();
  drawPolybar(ctx, { shape: frame, colors: CARD, line: LINE, lineWidth: 1.4 });
  Object.assign(ctx, { strokeStyle: '#fffaf0', lineWidth: size * 0.07, lineCap: 'round' });
  ctx.beginPath();
  ctx.moveTo(x + size * 0.27, y + size / 2);
  ctx.lineTo(x + size * 0.73, y + size / 2);
  ctx.stroke();
}

// The app (phone/phone.js says what one is). state: the server's answer to
// /world/api/state.
export function ankifeedApp(state) {
  const ankifeed = new CardFeed(state);
  // a page that is closed says how far the feed has come
  window.addEventListener('pagehide', () => ankifeed.keep(true));
  return {
    id: 'ankifeed',
    name: 'Card Feed',
    sign,
    screens: {
      '': { build: (view) => panel(view, ankifeed) },
      deck: { title: 'Deck', build: (view) => chooser(view, ankifeed) },
    },
    beside: { form: ribbon, label: 'Card Feed: your cards, one after the other', build: (view) => feedRibbon(view, ankifeed) },
    // what the feed adds to the Settings' pages (apps/settings)
    settings: {
      ai(box) {
        box.append(el('p', { class: 'wd-label', text: 'Card Feed' }), el('p', { class: 'wd-muted', text: AI_USE }));
      },
    },
  };
}
