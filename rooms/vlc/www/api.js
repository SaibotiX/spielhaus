// rooms/vlc/www/api.js — the calls the room's own page makes beside the
// playing itself (that is the engine's: engine/api.js): the shelves, where
// things were left, a subtitle's words.

import { ask } from './engine/api.js';

export { Refusal, artAddress } from './engine/api.js';

export const api = {
  shelves: () => ask('GET', 'library'),
  shelf: (id) => ask('GET', `library/${id}`),
  places: () => ask('GET', 'places'),
  place: (id, second, length) => ask('PUT', `places/${id}`, { second, length }),
  forget: (id) => ask('DELETE', `places/${id}`),
  words: (id, number, at, since) => ask('GET', `subtitles/${id}/${number}?at=${Math.max(0, Math.floor(at))}&since=${since}`),
};

// Tell the room where a file stands as the page is being left: the browser
// sends it on although the page is going.
export function placeOnLeaving(id, second, length) {
  fetch(`/vlc/api/places/${id}`, { method: 'PUT', credentials: 'same-origin', keepalive: true,
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ second, length }) }).catch(() => {});
}
