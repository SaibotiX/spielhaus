// rooms/world/www/games/vocabulary/rules.js — the rules of a vocabulary duel
// and its winning condition, the shape.
//
// Both sides answer cards at the same time, each at its own pace. `share` is
// how much of the shape is the player's: 0.5 at the start, 1 is a win, 0 a
// loss. A right answer wins share, the more the quicker it came; a wrong one
// gives share away; the opponent's answers do the same from the other side.
// Nothing here knows about time passing, screens or chance: a state goes in,
// a new state comes out, so the rules can be read and tested on their own.

export function begin() {
  return { share: 0.5, right: 0, wrong: 0 };
}

function moved(state, change) {
  return { ...state, share: Math.min(1, Math.max(0, state.share + change)) };
}

// The player answered a card after `seconds`.
export function playerAnswered(state, level, right, seconds) {
  if (!right) return { ...moved(state, -level.loss), wrong: state.wrong + 1 };
  const quick = Math.max(0, 1 - seconds / level.slowSeconds);
  return { ...moved(state, level.gain + level.quickBonus * quick), right: state.right + 1 };
}

// The opponent answered one of its own cards.
export function opponentAnswered(state, level, right) {
  return moved(state, right ? -level.opponent.gain : level.opponent.loss);
}

// 'won', 'lost', or null while the duel goes on.
export function verdict(state) {
  if (state.share >= 1) return 'won';
  if (state.share <= 0) return 'lost';
  return null;
}
