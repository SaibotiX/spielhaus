// rooms/world/www/plans/pond/koi/showa/options.js — the Showa, a kind of koi:
// black, with patches of red and of white; the sanke's dark twin. What can be
// chosen about it: what it is called, its colours (a scale's three faces:
// top, left, right), the patches it may have (how many, how large, between
// which shares of its length from the tail's tip to the nose, how far off the
// middle of its back) and what it may wear on its head. How likely it is to
// come is not said here: that is a pond's own number (its stock, in the
// place's grid.json).

export default {
  word: 'Showa',
  about: 'Black, with patches of red and of white.',
  base: ['#4a4d57', '#33353d', '#212227'],
  head: '#3d4049',
  fins: ['#5a5d68', '#3f414a', '#2a2b31'],
  patches: [
    { colors: ['#ff8a66', '#ea4a30', '#bf2f20'], count: [2, 3], size: [0.07, 0.12], along: [0.3, 0.8], across: 0.05 },
    { colors: ['#ffffff', '#f0ebe0', '#e0d8c9'], count: [2, 3], size: [0.05, 0.09], along: [0.3, 0.8], across: 0.07 },
  ],
  crown: { color: '#ea4a30', chance: 0.6, size: [0.03, 0.05] },
};
