// rooms/world/www/plans/pond/api.js — the calls a pond makes to the room's
// server (app/pond/routes.py), which keeps what lives in it. A pond is
// known there by its address: its grid's id and its name (grid/name).

import { call } from '../../api.js';

export function pondApi(address) {
  const at = `ponds/${address}`;
  return {
    state: () => call('GET', at),
    tell: (told) => call('POST', `${at}/reviews`, told),
    koi: (number) => call('GET', `${at}/koi/${number}`),
    summarize: (number, cards) => call('POST', `${at}/koi/${number}/summary`, { cards }),
    trees: (before = 0) => call('GET', `${at}/trees?before=${before}`),
    lost: (before = 0) => call('GET', `${at}/lost?before=${before}`),
    plant: (tree, dx, dy) => call('POST', `${at}/trees/${tree}/place`, { dx, dy }),
    takeBack: (tree) => call('DELETE', `${at}/trees/${tree}/place`),
  };
}
