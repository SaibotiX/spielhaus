// rooms/world/www/games/vocabulary/api.js — the calls the vocabulary duel
// makes to the room's server (app/games/vocabulary/routes.py).

import { call } from '../../api.js';

export const api = {
  ebooks: () => call('GET', 'ebooks'),
  startDuel: (encounter, talk) => call('POST', 'duels', { encounter, talk }),
  answers: (duel, answers, want) => call('POST', `duels/${duel}/answers`, { answers, want }),
  result: (duel, won, seconds) => call('POST', `duels/${duel}/result`, { won, seconds }),
};
