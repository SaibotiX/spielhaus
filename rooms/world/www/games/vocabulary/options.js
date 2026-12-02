// rooms/world/www/games/vocabulary/options.js — what the vocabulary duel adds
// to the phone's Settings (apps/settings says what a part is): the e-book
// its words come from, and what it asks the AI.

import { el } from '../../ui/dom.js';
import { ebookChoice } from '../../ui/choice.js';
import { api } from './api.js';

const AI_USE = 'The opponent may ask about your day. The AI then writes a few sentences about it, and the duel takes its words from them.';

export const settings = {
  async sources(box, { state, say }) {
    box.append(el('p', { class: 'wd-muted', text: 'Looking at the bookshelf…' }));
    const shelf = await api.ebooks();
    ebookChoice(box, { id: 'wdEbook', label: 'Vocabulary from', option: 'ebook', state, shelf, say,
      none: 'Without a book there are no words to duel with.' });
  },
  ai(box) {
    box.append(el('p', { class: 'wd-label', text: 'Before a duel' }), el('p', { class: 'wd-muted', text: AI_USE }));
  },
};
