// rooms/world/www/games/reading/reader/window.js — the window a book is read
// in: the KOReader room's own page (ui/guest.js shows it, in a frame as
// large as the screen allows), under a strip of the game's own that says
// how far the task has come and closes the book.
//
// While the reader cannot be shown (the player is not logged in there, or
// the room is down) the window says so and what to do about it.

import { el } from '../../../ui/dom.js';
import { openGuest } from '../../../ui/guest.js';
import { Follow } from './follow.js';
import { READER_LOGIN, READER_PAGE, reader } from './koreader.js';

const LOOK_SECONDS = 1.5;
// Why the reader cannot be asked. With these there is no page of the
// reader to show; with the others (TROUBLE, WAITING) the reader stays on the
// screen.
const NO_PAGE = {
  login: 'You are not logged in to the KOReader room in this browser. Log in there, then come back to this window.',
  down: 'The KOReader room does not answer. It may be starting, or it is switched off.',
};
const TROUBLE = {
  no_book: 'KOReader does not find this book in its library. Choose another book in the options, or look for it in KOReader below.',
  no_text: 'KOReader shows this book in a way that has no text to count. Open it with KOReader\'s own book engine (its "Open with" offers it).',
  not_running: 'KOReader is not running yet.',
  refused: 'The KOReader room refused the question. Open it in a tab of its own to see what it says.',
};
const WAITING = {
  missing: 'KOReader has not been handed in to the KOReader room yet (the section "First start" of rooms/koreader/README.md says how).',
  stopped: 'KOReader is closed. It starts when its page is shown; if it stays closed, press its Start button below.',
  busy: 'KOReader is busy (it may be opening the book)…',
};

document.head.append(el('link', { rel: 'stylesheet', href: new URL('../reading.css', import.meta.url).href }));

// Open the window. task: what the server answered to the sitting's start;
// report(told): tells the server the stretch read so far. Resolves, when
// the book is closed, with {told, seconds}: the stretch as it was last told
// (null when nothing of the book was seen) and how long the book lay open.
export function openReader(layer, { task, report }) {
  return new Promise((resolve) => {
    const started = performance.now();
    let timer = null;
    const guest = openGuest(layer, {
      title: task.book.title, guest: 'KOReader', page: READER_PAGE, closing: 'Close the book',
      login: { address: READER_LOGIN, label: 'Open the KOReader room' },
      leave() {
        clearTimeout(timer);
        return follow.close();
      },
      onclose: (told) => resolve({ told, seconds: (performance.now() - started) / 1000 }),
    });
    const view = {
      trouble(code) {
        // with these there is no page of the reader to show
        if (code in NO_PAGE) guest.hide();
        guest.say(NO_PAGE[code] || TROUBLE[code] || TROUBLE.refused, code === 'login');
      },
      waiting(state) {
        guest.show();
        guest.say(WAITING[state] || 'KOReader is starting…');
      },
      opening() {
        guest.show();
        guest.say(`Opening “${task.book.title}”…`);
      },
      unheard(sentence) {
        guest.say(sentence);
      },
      progress({ sentences, goal, reached }) {
        guest.show();
        guest.say('');
        guest.tell(reached ? `${sentences} sentences: that is enough. Read this page to its end, then close the book.`
          : `${sentences} of at least ${goal} sentences`, reached);
      },
    };
    const follow = new Follow({ task, reader, report, view });
    const tick = async () => {
      if (!document.hidden) await follow.look();
      if (guest.open) timer = setTimeout(tick, LOOK_SECONDS * 1000);
    };
    guest.tell(task.sentences > 0 ? `${task.sentences} of at least ${task.goal} sentences`
      : `At least ${task.goal} sentences`);
    guest.say('Looking for the reader…');
    tick();
  });
}
