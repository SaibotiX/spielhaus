// rooms/world/www/plans/screen/api.js — the calls a screen makes to the
// room's server (app/films/routes.py): which kinds of film the house has,
// one kind's films, and where a film's video is fetched from.

import { call } from '../../api.js';

export const api = {
  kinds: () => call('GET', 'films'),
  kind: (kind) => call('GET', `films/kinds/${kind}`),
};

export const filmAddress = (id) => `/world/api/films/${id}`;
