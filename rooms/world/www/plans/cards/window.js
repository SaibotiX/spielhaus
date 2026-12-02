// rooms/world/www/plans/cards/window.js — the window the cards are done in:
// the Anki room's own screens (ui/guest.js shows them, in a frame as large
// as the screen allows), under a strip of the game's own with a line for
// whoever of the place watches the cards (a pond says how far the next koi
// is) and the button that puts the cards away.
//
// While the Anki room cannot be shown (the player is not logged in there,
// or the room is down) the window says so and what to do about it.

import { openGuest } from '../../ui/guest.js';
import { CARDS_LOGIN, CARDS_PAGE } from '../../rooms/anki.js';

const LOOK_SECONDS = 2;
// Why the room cannot be asked. With these there is no page of the room to
// show; with the others (WAITING) its page stays on the screen.
const NO_PAGE = {
  login: 'You are not logged in to the Anki room in this browser. Log in there, then come back to this window.',
  down: 'The Anki room does not answer. It may be starting, or it is switched off.',
  missing: 'Anki itself has not been handed in to the Anki room yet (the section "First start" of rooms/anki/README.md says how).',
};
const WAITING = {
  engine_down: 'Anki\'s engine is starting…',
  closed: 'The Anki room has its collection closed right now (it may be exchanging it with AnkiWeb)…',
};

// Open the window. look(closing): one look at the cards, by everybody who
// watches them (closing: the window is being closed, so it is the last);
// answers a promise of {trouble: why the room could not be asked, or '',
// line: what to say in the strip}. Answers what ui/window.js answers.
export function openCards(layer, { look }, onclose) {
  let timer = null;
  const guest = openGuest(layer, {
    title: 'Your cards', guest: 'Anki', page: CARDS_PAGE, closing: 'Put the cards away',
    login: { address: CARDS_LOGIN, label: 'Open the Anki room' },
    leave() {
      clearTimeout(timer);
      return look(true);
    },
    onclose,
  });
  const show = ({ trouble, line }) => {
    if (trouble in NO_PAGE) {
      guest.hide();
      guest.say(NO_PAGE[trouble], trouble === 'login');
      return;
    }
    // busy, or its engine not ready: its own page says so better than this strip could
    guest.show();
    guest.say(WAITING[trouble] || '');
    guest.tell(line);
  };
  const tick = async () => {
    if (!document.hidden) show(await look(false));
    if (guest.open) timer = setTimeout(tick, LOOK_SECONDS * 1000);
  };
  guest.say('Looking for the Anki room…');
  tick();
  return guest;
}
