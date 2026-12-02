// rooms/world/www/games/reading/api.js — the calls the reading game makes to
// the room's server (app/games/reading/routes.py). What the reader says is
// asked of the reader itself, by reader/koreader.js.

import { call } from '../../api.js';

export const api = {
  ebooks: () => call('GET', 'reading/ebooks'),
  sit: (encounter) => call('POST', 'reading/sittings', { encounter }),
  pages: (sitting, told) => call('POST', `reading/sittings/${sitting}/pages`, told),
  close: (sitting, told) => call('POST', `reading/sittings/${sitting}/close`, told),
  sitting: (sitting) => call('GET', `reading/sittings/${sitting}`),
  answers: (sitting, answers) => call('POST', `reading/sittings/${sitting}/answers`, { answers }),
};
