// rooms/world/www/games/vocabulary/game.js — the vocabulary duel, the game of
// the grove of words: the opponent greets the player (and, when the AI may
// be used, asks about the player's day), the two duel over a shape with
// cards of Japanese vocabulary, and a win puts a badge into the player's
// chronicles.
//
// A game is what an encounter names in its grid.json ("game"). The walk
// fetches this file when the player meets the opponent and calls play();
// until play() answers, the screen is the game's.

import { Refusal } from '../../api.js';
import { generator } from '../../engine/rng.js';
import { api } from './api.js';
import { Duel } from './duel.js';
import { DuelView } from './duelview.js';
import { LEVELS } from './levels.js';
import { farewell, meet } from './talk.js';

const PLAYER_COLOR = '#f0654a';

// Run the duel on the screen until it is over; answers its result.
function duel(layer, { encounter, opponent, player, level, started }) {
  let match = null;
  const view = new DuelView(layer, {
    title: encounter.title,
    sides: {
      player: { name: player.def.options.name, sprite: player, color: PLAYER_COLOR },
      opponent: { name: opponent.def.options.name, sprite: opponent, color: opponent.def.options.body[0] },
    },
    choose: (index) => match.choose(index),
  });
  match = new Duel({
    cards: started.cards, level, view, chance: generator(Date.now()),
    send: (answers, want) => api.answers(started.duel, answers, want),
  });
  match.begin();
  let last = performance.now();
  const frame = (now) => {
    if (match.result) return;
    match.tick(Math.min(0.25, (now - last) / 1000));    // a hidden tab pauses both sides
    last = now;
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  return match.over.finally(() => view.close());
}

// context: {layer, state, encounter, opponent, player, rematch}. Answers
// {won, badges?, record?}: the player's chronicles as the server has them now.
export async function play({ layer, state, encounter, opponent, player, rematch }) {
  const level = LEVELS[encounter.difficulty];
  if (!level) throw new Error(`no level "${encounter.difficulty}"`);
  const lines = opponent.def.options.lines;
  let trouble = '';
  for (;;) {
    const told = await meet(layer, {
      title: encounter.title, opponent, trouble,
      lines: { ...lines, greeting: rematch ? lines.again : lines.greeting },
      askAboutDay: state.options.ai && state.ai.available,
    });
    if (!told) return { won: false };
    let started;
    try {
      started = await api.startDuel(encounter.id, told.talk);
    } catch (error) {
      if (!(error instanceof Refusal)) throw error;
      trouble = error.sentence;       // shown in the meeting, which opens again
      continue;
    }
    const result = await duel(layer, { encounter, opponent, player, level, started });
    const news = [];
    let badges;
    let record;
    try {
      if (result.unsent.length > 0) await api.answers(started.duel, result.unsent, 0);
      const answer = await api.result(started.duel, result.won, result.seconds);
      ({ badges, record } = answer);
      if (answer.badge) news.push(`A new badge for your chronicles: ${answer.badge}.`);
    } catch (error) {
      if (!(error instanceof Refusal)) throw error;
      news.push(`The room did not hear how the duel ended, so it does not count: ${error.sentence}`);
      result.won = false;
    }
    await farewell(layer, { title: encounter.title, opponent, result, news, line: result.won ? lines.win : lines.lose });
    return { won: result.won, badges, record };
  }
}
