// rooms/world/www/apps/ankifeed/api.js — the calls Card Feed makes to the
// room's server (app/ankifeed/routes.py says what each takes and answers).
// The cards themselves are not asked for here: they are the Anki room's
// (rooms/anki.js).

import { call } from '../../api.js';

export const feedApi = {
  state: () => call('GET', 'ankifeed'),
  // `last`: the page is being closed, and the call is to outlive it
  place: (deck, position, last = false) => call('PUT', `ankifeed/decks/${deck}/place`, { position }, last),
  pairs: (deck, cards) => call('POST', 'ankifeed/pairs', { deck, cards }),
  guide: (deck) => call('GET', `ankifeed/decks/${deck}/guide`),
  askGuide: (deck, cards) => call('POST', `ankifeed/decks/${deck}/guide`, { cards }),
  dropGuide: (deck) => call('DELETE', `ankifeed/decks/${deck}/guide`),
};
