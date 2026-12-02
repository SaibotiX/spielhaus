// rooms/world/www/plans/pond/window.js — the window that opens at a pond's
// shore: how the day stands (the cards for the next koi, the cards the day
// still asks for), every koi that swims in it, the oldest first, and which
// kinds may come and how likely each is. A koi of the list is looked at
// closely by pressing it (facts.js).

import { moment } from '../../ui/dates.js';
import { clear, el } from '../../ui/dom.js';
import { openWindow } from '../../ui/window.js';
import { standing } from './keep.js';

// The pond's own style sheet, fetched with the pond's part of the page.
document.head.append(el('link', { rel: 'stylesheet', href: new URL('./pond.css', import.meta.url).href }));

const NOBODY = 'No koi swims here yet. One comes with every few cards you answer.';
const UNHEARD = 'The Anki room cannot be asked right now: the pond is shown as it was last known.';

// Open the window. pond: the feature's own parts (plan.js lists them).
// Answers what ui/window.js answers.
export function openPond(layer, pond, onclose) {
  const { keep, settings } = pond;
  let facts = null;
  let looked = null;           // the koi that is looked at closely, or null for the list
  const letGo = () => { if (facts) facts.close(); facts = null; };
  const sheet = openWindow(layer, { title: 'The pond', wide: true, onclose: () => { letGo(); unwatch(); onclose(); } });

  function list() {
    const state = keep.state;
    const rows = el('ul', { class: 'wd-list' });
    const full = state.koi.length >= settings.holds;
    state.koi.forEach((koi, index) => {
      const next = full && index === 0 ? 'The oldest: it leaves for the tree when the next koi comes.' : '';
      rows.append(el('li', {}, [el('button', { class: 'wd-row wd-koi-row', type: 'button',
        onclick: () => { looked = koi; draw(); } }, [
        pond.portrait(koi, 132),
        el('span', { class: 'wd-koi-row-words' }, [
          el('span', { class: 'wd-row-text', text: `${pond.word(koi.kind)} · No. ${koi.id}` }),
          el('span', { class: 'wd-muted', text: `Came on ${moment(koi.born)}.` }),
          next && el('span', { class: 'wd-muted', text: next }),
        ]),
      ])]));
    });
    const stock = el('ul', { class: 'wd-koi-stock' }, Object.keys(settings.stock).map((kind) => el('li', {}, [
      pond.pictured(kind, 84),
      el('span', {}, [el('strong', { text: pond.word(kind) }), el('br'),
        el('span', { class: 'wd-muted', text: `${pond.share(kind)} in 100` })]),
    ])));
    const lines = [standing(state, settings.each, settings.daily)];
    if (settings.daily > 0 && state.today && state.done < settings.daily && state.koi.length > 0) {
      lines.push(`If today ends with fewer than ${settings.daily} cards, the pond loses its rarest koi.`);
    }
    sheet.body.append(
      el('p', { class: 'wd-koi-standing', text: lines.filter(Boolean).join('. ') }),
      ...(keep.heard ? [] : [el('p', { class: 'wd-muted', text: UNHEARD })]),
      el('p', { class: 'wd-label', text: `In the pond: ${state.koi.length} of ${settings.holds}` }),
      state.koi.length ? rows : el('p', { class: 'wd-muted', text: NOBODY }),
      el('p', { class: 'wd-label wd-koi-head', text: 'What may come' }),
      stock,
    );
  }

  function draw() {
    letGo();
    clear(sheet.body);
    if (!keep.state) {
      sheet.body.append(el('p', { class: 'wd-muted', text: 'The room does not say how the pond stands. Try again in a moment.' }));
    } else if (looked) {
      sheet.body.append(el('button', { class: 'wd-row', type: 'button', text: '‹ All the koi',
        onclick: () => { looked = null; draw(); } }));
      const box = el('div', { class: 'wd-koi-facts' });
      sheet.body.append(box);
      facts = pond.facts(box, looked);
    } else list();
  }

  // the list follows the pond; a koi that is looked at closely stays as it is
  const unwatch = keep.watch(() => { if (!looked) draw(); });
  draw();
  return sheet;
}
