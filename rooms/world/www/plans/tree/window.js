// rooms/world/www/plans/tree/window.js — the window that opens at a tree: its
// brooches, in the order they came, each to be pressed for what is known of
// the koi it was (the pond shows that). A tree that still stands by its
// pond also shows the places that are free; an old tree that was planted
// out can be taken back into the book from here.

import { date } from '../../ui/dates.js';
import { clear, el } from '../../ui/dom.js';
import { openWindow } from '../../ui/window.js';

const BROOCH = 56;           // CSS pixels of a brooch in the window

// Open the window. pond: the pond the tree belongs to (what its feature
// offers: portrait, facts, keep); tree: {id, brooches, full?} (full: when
// it went into the book: an old tree); holds: how many brooches a tree
// carries; back(): take the old tree back into the book (a promise).
// Answers what ui/window.js answers.
export function openTree(layer, { pond, tree, holds, back }, onclose) {
  const old = tree.full !== undefined;
  let facts = null;
  const letGo = () => { if (facts) facts.close(); facts = null; };
  const sheet = openWindow(layer, { title: old ? `An old tree (No. ${tree.id})` : 'The tree', wide: true,
    onclose: () => { letGo(); onclose(); } });
  const box = el('div', { class: 'wd-koi-facts' });
  const trouble = el('p', { class: 'wd-error', role: 'alert' });
  const count = tree.brooches.length;
  const about = old ? `It was full on ${date(tree.full)} and carries ${count} brooches. Its place is the book; here it only stands to be looked at.`
    : `${count} of ${holds} brooches. ${count >= holds ? 'It is full: when the next koi leaves the pond, this tree goes into the book and a young one takes the brooch.'
      : 'Every koi that leaves the pond hangs here, for good.'}`;
  const buttons = tree.brooches.map((koi) => {
    const button = el('button', { class: 'wd-brooch', type: 'button', 'aria-label': `The brooch of koi No. ${koi.id}` },
      [pond.portrait(koi, BROOCH, true)]);
    button.addEventListener('click', () => {
      letGo();
      clear(box);
      buttons.forEach((other) => other.classList.toggle('wd-brooch-on', other === button));
      facts = pond.facts(box, koi);
    });
    return button;
  });
  const free = old ? [] : Array.from({ length: Math.max(0, holds - count) }, () => el('span', { class: 'wd-brooch-place',
    text: '·', 'aria-hidden': 'true' }));
  sheet.body.append(
    el('p', { text: about }),
    el('p', { class: 'wd-muted', text: count ? 'Press a brooch for the koi it was.' : 'No brooch hangs on it yet.' }),
    el('div', { class: 'wd-brooches' }, [...buttons, ...free]),
    box, trouble,
  );
  if (old) {
    const give = el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Take it back into the book' });
    give.addEventListener('click', async () => {
      give.disabled = true;
      try {
        await back();
        sheet.close();
      } catch (error) {
        if (!error.sentence) throw error;
        trouble.textContent = error.sentence;
        give.disabled = false;
      }
    });
    sheet.body.append(el('div', { class: 'wd-buttons' }, [give]));
  }
  return sheet;
}
