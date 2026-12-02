// rooms/world/www/apps/ankifeed/chooser.js — the screen on which the deck is
// chosen that the feed runs on: the decks of the Anki room as that room
// lists them, each under the deck it lies in, with how many cards it holds.
// A deck is chosen together with the decks inside it.

import { CARDS_LOGIN } from '../../rooms/anki.js';
import { clear, el } from '../../ui/dom.js';

const ABOUT = 'The feed reads the deck you choose from its first card to its last, together with the decks inside it, '
  + 'and then begins again.';
const NONE = 'The Anki room has no deck with cards yet.';
const STEP = 16;             // CSS pixels a deck is set in under the deck it lies in

// Build the screen into `view` (phone/phone.js says what that is).
export function chooser(view, ankifeed) {
  const note = el('p', { class: 'wd-muted', role: 'status' });
  const login = el('a', { class: 'wd-button', href: CARDS_LOGIN, target: '_blank', rel: 'noopener', text: 'Open the Anki room', hidden: true });
  const list = el('ul', { class: 'wd-list' });
  view.body.append(el('p', { class: 'wd-muted', text: ABOUT }), note, el('div', { class: 'wd-buttons' }, [login]), list);
  const choose = async (deck) => {
    try {
      await ankifeed.choose({ ankifeed_deck: String(deck) });
      view.go('ankifeed');
    } catch (error) {
      if (!error.sentence) throw error;
      note.textContent = error.sentence;
    }
  };
  const draw = () => {
    clear(list);
    login.hidden = ankifeed.trouble !== 'login';
    // decks that were read before stay to choose from only while the room can be asked
    if (ankifeed.trouble || !ankifeed.decks) {
      note.textContent = ankifeed.trouble ? ankifeed.cardsSays() : 'Asking the Anki room for its decks…';
      return;
    }
    note.textContent = ankifeed.decks.rows.length === 0 ? NONE : '';
    for (const deck of ankifeed.decks.rows) {
      const name = el('span', { class: 'wd-row-text', text: deck.name });
      const row = el('button', { class: deck.id === ankifeed.deck ? 'wd-row wd-row-on' : 'wd-row', type: 'button',
        onclick: () => choose(deck.id) }, [name,
        el('span', { class: 'wd-muted', text: deck.cards === 1 ? '1 card' : `${deck.cards.toLocaleString()} cards` })]);
      row.style.paddingLeft = `${2 + deck.depth * STEP}px`;
      list.append(el('li', {}, [row]));
    }
  };
  return {
    // asked anew whenever the screen comes into sight: a deck may have been made meanwhile
    show() {
      draw();
      ankifeed.learn().then(draw);
    },
  };
}
