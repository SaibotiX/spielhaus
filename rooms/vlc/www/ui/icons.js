// rooms/vlc/www/ui/icons.js — the few signs on the page's buttons, each a
// small drawing of the room's own (ui/dom.js draws them): nothing is
// fetched for them, and none is a letter of some font that a device might
// lack.

import { drawing } from './dom.js';

const SIGNS = {
  play: { fills: ['M8 5v14l11-7z'] },
  pause: { fills: ['M6 5h4v14H6z', 'M14 5h4v14h-4z'] },
  stop: { fills: ['M6 6h12v12H6z'] },
  next: { fills: ['M6 5l9 7-9 7z', 'M16 5h2v14h-2z'] },
  previous: { fills: ['M18 5l-9 7 9 7z', 'M6 5h2v14H6z'] },
  back: { lines: ['M11 5L7 8l4 3', 'M7 8h6a5.5 5.5 0 1 1-5.2 7.3'] },
  forward: { lines: ['M13 5l4 3-4 3', 'M17 8h-6a5.5 5.5 0 1 0 5.2 7.3'] },
  volume: { fills: ['M4 9v6h4l5 4V5L8 9z'], lines: ['M16 9a4 4 0 0 1 0 6', 'M18.5 6.5a8 8 0 0 1 0 11'] },
  mute: { fills: ['M4 9v6h4l5 4V5L8 9z'], lines: ['M16 9l5 6', 'M21 9l-5 6'] },
  subtitles: { lines: ['M3 5h18v14H3z', 'M6 12h5', 'M13 12h5', 'M6 15.5h8'] },
  sound: { lines: ['M9 17V6l10-2v11'], fills: ['M9 17a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0z', 'M19 15a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0z'] },
  picture: { lines: ['M4 7h9', 'M17 7h3', 'M4 12h3', 'M11 12h9', 'M4 17h11', 'M19 17h1'],
    fills: ['M13 5h4v4h-4z', 'M7 10h4v4H7z', 'M15 15h4v4h-4z'] },
  playing: { lines: ['M4 17a8 8 0 1 1 16 0', 'M12 14l4-5'], fills: ['M10.5 14a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0z'] },
  full: { lines: ['M4 9V4h5', 'M15 4h5v5', 'M20 15v5h-5', 'M9 20H4v-5'] },
  small: { lines: ['M9 4v5H4', 'M15 4v5h5', 'M20 15h-5v5', 'M4 15h5v5'] },
  beside: { lines: ['M3 5h18v14H3z'], fills: ['M12 12h7v5h-7z'] },
  left: { lines: ['M15 5l-7 7 7 7'] },
  down: { lines: ['M5 9l7 7 7-7'] },
  close: { lines: ['M6 6l12 12', 'M18 6L6 18'] },
  search: { lines: ['M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13z', 'M15.5 15.5L20 20'] },
  about: { lines: ['M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z', 'M12 11v6'], fills: ['M11 7h2v2h-2z'] },
  folder: { lines: ['M3 6h6l2 2h10v11H3z'] },
  film: { lines: ['M4 5h16v14H4z', 'M8 5v14', 'M16 5v14', 'M4 9.5h4', 'M4 14.5h4', 'M16 9.5h4', 'M16 14.5h4'] },
  song: { lines: ['M9 17V6l10-2v11'], fills: ['M9 17a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0z', 'M19 15a3 2.5 0 1 1-6 0 3 2.5 0 0 1 6 0z'] },
  loop: { lines: ['M17 3l3 3-3 3', 'M4 11V9a3 3 0 0 1 3-3h13', 'M7 21l-3-3 3-3', 'M20 13v2a3 3 0 0 1-3 3H4'] },
  mixed: { lines: ['M16 4h4v4', 'M4 20L20 4', 'M16 20h4v-4', 'M4 4l5 5', 'M14 14l6 6'] },
  snapshot: { lines: ['M4 8h3l2-3h6l2 3h3v11H4z', 'M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z'] },
  check: { lines: ['M5 12l5 5 9-10'] },
  list: { lines: ['M8 6h12', 'M8 12h12', 'M8 18h12', 'M4 6h.5', 'M4 12h.5', 'M4 18h.5'] },
  leave: { lines: ['M14 4h6v16h-6', 'M4 12h11', 'M11 8l4 4-4 4'] },
};

// The drawing for the sign `name`.
export function icon(name) {
  return drawing(SIGNS[name] || {}, name);
}
