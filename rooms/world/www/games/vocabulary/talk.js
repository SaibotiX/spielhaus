// rooms/world/www/games/vocabulary/talk.js — the words before and after a
// duel: the opponent's greeting with, when the AI may be used, its question
// about the player's day and a field to answer it in; and afterwards what it
// has to say about how the duel went.

import { el } from '../../ui/dom.js';
import { speaker } from '../../ui/speaker.js';
import { openWindow } from '../../ui/window.js';

const TALK_LIMIT = 500;      // characters the player may tell

// The meeting. Resolves with {talk} to duel (talk: what the player told, or
// '' for nothing) or with null when the player walks away. `trouble` is a
// sentence about why the last try did not start.
export function meet(layer, { title, opponent, lines, askAboutDay, trouble }) {
  return new Promise((resolve) => {
    let answered = false;
    const answer = (value) => {
      if (answered) return;
      answered = true;
      resolve(value);
      sheet.close();
    };
    const sheet = openWindow(layer, { title, wide: true, onclose: () => answer(null) });
    sheet.body.append(speaker(opponent, askAboutDay ? [lines.greeting, lines.question] : [lines.greeting]));
    if (trouble) sheet.body.append(el('p', { class: 'wd-error', role: 'alert', text: trouble }));
    const buttons = el('div', { class: 'wd-buttons' });
    if (askAboutDay) {
      const field = el('textarea', { class: 'wd-field', rows: 3, maxlength: TALK_LIMIT,
        'aria-label': 'Your answer', placeholder: 'Tell it something, in any language…' });
      // A key still held from walking here repeats into the field: nothing
      // is typed until a key is pressed anew.
      let pressed = false;
      field.addEventListener('keydown', (event) => {
        if (!event.repeat) pressed = true;
        else if (!pressed) event.preventDefault();
      });
      sheet.body.append(field);
      buttons.append(el('button', { class: 'wd-button wd-main', type: 'button', text: 'Tell it, and duel',
        onclick: () => answer({ talk: field.value.trim() }) }));
      buttons.append(el('button', { class: 'wd-button', type: 'button', text: 'Just duel',
        onclick: () => answer({ talk: '' }) }));
      field.focus();
    } else {
      buttons.append(el('button', { class: 'wd-button wd-main', type: 'button', text: 'Duel',
        onclick: () => answer({ talk: '' }) }));
    }
    buttons.append(el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Walk away',
      onclick: () => answer(null) }));
    sheet.body.append(buttons);
  });
}

// After the duel. Resolves when the player goes on. result: {won, right,
// wrong, seconds}; news: lines about a badge or about trouble.
export function farewell(layer, { title, opponent, line, result, news }) {
  return new Promise((resolve) => {
    const sheet = openWindow(layer, { title: result.won ? 'You won' : 'You lost', wide: true, onclose: resolve });
    const counted = `${result.right} right, ${result.wrong} wrong, ${Math.round(result.seconds)} seconds`;
    sheet.body.append(
      speaker(opponent, [line]),
      el('p', { class: 'wd-muted', text: `${title}: ${counted}.` }),
      ...news.map((text) => el('p', { class: 'wd-news', text })),
      el('div', { class: 'wd-buttons' }, [
        el('button', { class: 'wd-button wd-main', type: 'button', text: 'Go on', onclick: () => sheet.close() }),
      ]),
    );
  });
}
