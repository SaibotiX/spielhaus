// rooms/world/www/characters/player/options.js — what can be chosen about the
// player's character: how fast it walks, how much room it takes, its colours.

export default {
  name: 'You',
  speed: 4.4,          // tiles per second at a full stride
  radius: 0.28,        // tiles: the circle that must fit between walls
  cloak: ['#ff9a6b', '#e85d43', '#a93a37'],   // the tribar's three faces
  head: ['#ffe9c7', '#f4c690', '#d99d63'],    // the cube's top, left, right
  shoes: ['#6d7fb3', '#4c5a8a', '#353f66'],
  eye: '#22313c',
};
