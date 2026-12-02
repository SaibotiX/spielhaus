// rooms/world/www/plans/plot/crops/sunfruit/options.js — the sunfruit, a crop
// for a planting tile: a plant that bears one glowing cube. What can be
// chosen about it: how long it grows, when it wants water, how much it
// gives, and its colours.

export default {
  word: 'sunfruit',          // what its harvest is called: "3 sunfruit"
  grow: 90,                  // seconds from seed to ripe, with water when it asks
  thirsts: [0.4],            // the shares of its growth at which it stops and wants water
  harvest: 1,                // how many a ripe plant gives
  carry: 6,                  // how many of them the player can carry
  earth: ['#a57a52', '#8a5f3d', '#6b472c'],
  stalk: ['#7cc56d', '#4f9a52'],
  leaf: ['#8fd27c', '#62b25e', '#3f8a4b'],
  dry: ['#c9c58f', '#a9a56f', '#857f52'],      // its leaves while it is thirsty
  unripe: ['#cfe9a1', '#a6cf7a', '#7fae5a'],
  fruit: ['#fff6c9', '#ffd966', '#f2a93b'],
  drop: '#58b6e0',
};
