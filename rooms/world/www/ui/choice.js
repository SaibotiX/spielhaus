// rooms/world/www/ui/choice.js — a choice among the library's e-books in the
// phone's settings: a list to pick from and, under it, how far the player is
// in the picked one. Several games choose a book each (the one the words
// come from, the one that is read), so the list is built here once and a
// game says only what is its own.

import { api } from '../api.js';
import { clear, el } from './dom.js';

// Fill `box`. {id: the field's id in the page; label; option: the name of
// the option that holds the choice; state; shelf: {ebooks: [{id, title,
// author, progress}], sentence} as the game's own listing answers it;
// none: what to say while no book is chosen; say(sentence): where trouble
// is told}.
export function ebookChoice(box, { id, label, option, state, shelf, none, say }) {
  clear(box);
  if (shelf.ebooks.length === 0) {
    box.append(el('p', { class: 'wd-label', text: label }), el('p', { class: 'wd-muted', text: shelf.sentence }));
    return;
  }
  const select = el('select', { id, class: 'wd-select' }, [
    el('option', { value: '', text: 'No book chosen' }),
    ...shelf.ebooks.map((ebook) => el('option', { value: ebook.id,
      text: ebook.author ? `${ebook.title} — ${ebook.author}` : ebook.title })),
  ]);
  select.value = state.options[option];
  const progress = el('p', { class: 'wd-muted' });
  const tell = () => {
    const chosen = shelf.ebooks.find((ebook) => ebook.id === select.value);
    progress.textContent = chosen ? chosen.progress : none;
  };
  select.addEventListener('change', async () => {
    try {
      const answer = await api.setOptions({ [option]: select.value });
      state.options = answer.options;
      say('');
    } catch (error) {
      say(error.sentence);
    }
    select.value = state.options[option];
    tell();
  });
  tell();
  box.append(el('label', { for: id, class: 'wd-label', text: label }), select, progress);
}
