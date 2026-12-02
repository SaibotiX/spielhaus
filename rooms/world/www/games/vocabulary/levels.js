// rooms/world/www/games/vocabulary/levels.js — how hard a vocabulary duel is.
// An encounter names its level (grid.json, "difficulty"), one of the keys of
// LEVELS below.
//
// The duel is over a shape that starts half the player's, half the
// opponent's; a level says how much of it an answer moves:
//   gain         the share a right answer wins
//   quickBonus   added on top for an answer given at once, falling to
//                nothing for one that took slowSeconds or longer
//   loss         the share a wrong answer gives away
//   opponent     how the other side plays: an answer every `seconds` (a
//                chance between the two), right with the chance `accuracy`,
//                worth `gain`, costing it `loss` when wrong

export const LEVELS = {
  easy: {
    gain: 0.05,
    quickBonus: 0.04,
    slowSeconds: 6,
    loss: 0.05,
    opponent: { seconds: [4.5, 8], accuracy: 0.6, gain: 0.045, loss: 0.03 },
  },
};
