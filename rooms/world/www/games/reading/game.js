// rooms/world/www/games/reading/game.js — the reading game, the game of the
// reading glade: its keeper asks the player to read at least so many
// sentences of the book chosen in the options, the book is read in the
// house's reader, and when it is closed the keeper asks about what was read
// and the player answers in their own words.
//
// A game is what an encounter names in its grid.json ("game"). The walk
// fetches this file when the player meets the keeper and calls play();
// until play() answers, the screen is the game's.
//
// The parts: talk (the keeper's windows), reader/ (the window the book is
// read in, and how the reader is asked what it shows), api (the server's
// side: the task, the count of sentences, the questions and their marks).

import { Refusal } from '../../api.js';
import { api } from './api.js';
import { openReader } from './reader/window.js';
import { ask, farewell, meet, wait } from './talk.js';

const QUESTIONS_LINE = 'Now tell me what you read. Take your time: I care about what you understood, not about your spelling.';
const MARKING_LINE = 'Let me read what you wrote.';

// context: {layer, state, encounter, opponent, player, rematch}. Answers
// {won, badges?, record?}: the player's chronicles as the server has them now.
export async function play({ layer, encounter, opponent, rematch }) {
  const lines = opponent.def.options.lines;
  const title = encounter.title;
  let task = null;
  let trouble = '';
  try {
    task = await api.sit(encounter.id);
  } catch (error) {
    if (!(error instanceof Refusal)) throw error;
    trouble = error.sentence;
  }
  const opened = await meet(layer, { title, opponent, line: rematch ? lines.again : lines.greeting, task, trouble });
  if (!opened || !task) return { won: false };

  const read = await openReader(layer, { task, report: (told) => api.pages(task.sitting, told) });
  if (!read.told) return { won: false };              // the book was never seen: nothing to count
  let now;
  try {
    now = await api.close(task.sitting, read.told);
    while (now.state !== 'done' && now.state !== 'unfinished' && now.state !== 'lost') {
      if (now.state === 'questions') {
        const answers = await ask(layer, { title, opponent, line: QUESTIONS_LINE, questions: now.questions });
        now = await api.answers(task.sitting, answers);
      } else {
        now = await wait(layer, { title, opponent, state: now.state, look: () => api.sitting(task.sitting),
          line: now.state === 'asking' ? lines.thinking : MARKING_LINE });
      }
    }
  } catch (error) {
    if (!(error instanceof Refusal)) throw error;
    now = { state: 'lost', sentence: error.sentence };
  }

  if (now.state === 'unfinished') {
    await farewell(layer, { title, opponent, result: { won: false }, news: [], line:
      `You have read ${now.sentences} of at least ${now.goal} sentences. I keep your place: come back and read on.` });
    return { won: false };
  }
  if (now.state === 'lost') {
    await farewell(layer, { title, opponent, line: lines.lose, news: [],
      result: { won: false, trouble: `The room lost track of this sitting, so it does not count: ${now.sentence}` } });
    return { won: false };
  }
  const news = now.badge ? [`A new badge for your chronicles: ${now.badge}.`] : [];
  let line = lines.unasked;
  if (now.asked) line = now.won ? lines.win : lines.lose;
  await farewell(layer, { title, opponent, line, result: now, news });
  return { won: now.won, badges: now.badges, record: now.record };
}
