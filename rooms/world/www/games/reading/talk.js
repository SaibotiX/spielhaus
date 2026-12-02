// rooms/world/www/games/reading/talk.js — what the keeper of the pages says
// and asks around a reading: the task at the meeting, the wait while the
// questions are made or the answers marked, the questions with a field for
// each answer, and at the end what became of it.

import { el } from '../../ui/dom.js';
import { speaker } from '../../ui/speaker.js';
import { openWindow } from '../../ui/window.js';

const ANSWER_LIMIT = 600;    // characters of one answer
const WAIT_SECONDS = 1.5;    // between two looks at the sitting
const MARKS = { right: ['✓', 'wd-right'], partly: ['~', 'wd-partly'], wrong: ['✗', 'wd-wrong'] };

function count(number, word) {
  return `${number} ${word}${number === 1 ? '' : 's'}`;
}

// The meeting. task: what the server answered to the sitting's start, or
// null when it refused (`trouble` then says why). Resolves true to open the
// book, false when the player walks away.
export function meet(layer, { title, opponent, line, task, trouble }) {
  return new Promise((resolve) => {
    let answered = false;
    const answer = (value) => {
      if (answered) return;
      answered = true;
      resolve(value);
      sheet.close();
    };
    const sheet = openWindow(layer, { title, wide: true, onclose: () => answer(false) });
    sheet.body.append(speaker(opponent, [line]));
    const buttons = el('div', { class: 'wd-buttons' });
    if (task) {
      const by = task.book.author ? ` by ${task.book.author}` : '';
      const lines = [`Read at least ${count(task.goal, 'sentence')} of “${task.book.title}”${by}. The page you end on is read to its end, so it may be a few more.`];
      if (task.sentences > 0) lines.push(`You have read ${task.sentences} of them already.`);
      lines.push(task.questions > 0
        ? `When you close the book, you are asked ${count(task.questions, 'question')} about what you read. Answer in your own words, in English.`
        : 'Nobody can question you today (the AI cannot be asked), so the reading is all there is to do.');
      sheet.body.append(el('div', { class: 'wd-task' }, lines.map((text) => el('p', { text }))));
      buttons.append(el('button', { class: 'wd-button wd-main', type: 'button', text: 'Open the book',
        onclick: () => answer(true) }));
    }
    if (trouble) sheet.body.append(el('p', { class: 'wd-error', role: 'alert', text: trouble }));
    buttons.append(el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Walk away',
      onclick: () => answer(false) }));
    sheet.body.append(buttons);
  });
}

// The wait while the AI works. look(): asks the server for the sitting.
// Resolves with the sitting once its state is no longer `state`, or with
// {state: 'lost', sentence} when the server no longer knows it.
export function wait(layer, { title, opponent, line, state, look }) {
  return new Promise((resolve) => {
    const sheet = openWindow(layer, { title, wide: true, closable: false });
    sheet.body.append(speaker(opponent, [line]));
    const again = async () => {
      let now;
      try {
        now = await look();
      } catch (error) {
        if (!error.sentence) throw error;
        // a room that is unreachable for a moment is asked again; one that
        // no longer knows the sitting has nothing more to say
        now = error.code === 'unreachable' ? { state } : { state: 'lost', sentence: error.sentence };
      }
      if (now.state === state) {
        setTimeout(again, WAIT_SECONDS * 1000);
        return;
      }
      sheet.close();
      resolve(now);
    };
    setTimeout(again, WAIT_SECONDS * 1000);
  });
}

// The questions. Resolves with the answers, one text for each question.
export function ask(layer, { title, opponent, line, questions }) {
  return new Promise((resolve) => {
    const sheet = openWindow(layer, { title, wide: true, closable: false });
    sheet.body.append(speaker(opponent, [line]));
    const fields = questions.map((question, index) => {
      const id = `wdAnswer${index}`;
      const field = el('textarea', { id, class: 'wd-field', rows: 2, maxlength: ANSWER_LIMIT,
        placeholder: 'In your own words, in English…' });
      sheet.body.append(el('div', { class: 'wd-question' }, [
        el('label', { for: id, class: 'wd-label', text: `${index + 1}. ${question}` }), field,
      ]));
      return field;
    });
    sheet.body.append(el('div', { class: 'wd-buttons' }, [
      el('button', { class: 'wd-button wd-main', type: 'button', text: 'Hand in my answers',
        onclick: () => {
          resolve(fields.map((field) => field.value.trim()));
          sheet.close();
        } }),
    ]));
    fields[0].focus();
  });
}

// The end. result: the sitting at its end ({won, asked, sentences, marks?,
// trouble?}); news: lines about a badge. Resolves when the player goes on.
export function farewell(layer, { title, opponent, line, result, news }) {
  return new Promise((resolve) => {
    const sheet = openWindow(layer, { title: result.won ? 'Well read' : title, wide: true, onclose: resolve });
    sheet.body.append(speaker(opponent, [line]));
    for (const mark of result.marks || []) {
      const [sign, look] = MARKS[mark.verdict];
      sheet.body.append(el('div', { class: 'wd-question' }, [
        el('p', { class: 'wd-label' }, [el('span', { class: look, text: `${sign} ` }), el('span', { text: mark.question })]),
        el('p', { class: 'wd-answer', text: mark.answer || '(no answer)' }),
        el('p', { class: 'wd-muted', text: mark.note }),
        mark.verdict === 'right' ? null : el('p', { class: 'wd-muted', text: `A good answer: ${mark.expected}` }),
      ]));
    }
    if (result.trouble) sheet.body.append(el('p', { class: 'wd-muted', text: result.trouble }));
    sheet.body.append(
      ...news.map((text) => el('p', { class: 'wd-news', text })),
      el('div', { class: 'wd-buttons' }, [
        el('button', { class: 'wd-button wd-main', type: 'button', text: 'Go on', onclick: () => sheet.close() }),
      ]),
    );
  });
}
