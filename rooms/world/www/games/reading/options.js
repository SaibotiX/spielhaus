// rooms/world/www/games/reading/options.js — what the reading game adds to the
// phone's Settings (apps/settings says what a part is): which book is read,
// and what it asks the AI.

import { el } from '../../ui/dom.js';
import { ebookChoice } from '../../ui/choice.js';
import { api } from './api.js';

const AI_USE = 'The AI makes up the keeper\'s questions about what you read, and marks what you answer.';

export const settings = {
  async sources(box, { state, say }) {
    box.append(el('p', { class: 'wd-muted', text: 'Looking at the bookshelf…' }));
    const shelf = await api.ebooks();
    ebookChoice(box, { id: 'wdReadingEbook', label: 'Which book to read', option: 'reading_ebook', state, shelf, say,
      none: 'Without a book the keeper of the pages has nothing to read with you.' });
  },
  ai(box) {
    box.append(el('p', { class: 'wd-label', text: 'After a reading' }), el('p', { class: 'wd-muted', text: AI_USE }));
  },
};
