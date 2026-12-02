// rooms/world/www/plans/pond/koi/sanke/options.js — the Sanke, a kind of koi:
// white, with patches of red and, over them, small marks of black. What can
// be chosen about it: what it is called, its colours (a scale's three faces:
// top, left, right), the patches it may have (how many, how large, between
// which shares of its length from the tail's tip to the nose, how far off the
// middle of its back) and what it may wear on its head. How likely it is to
// come is not said here: that is a pond's own number (its stock, in the
// place's grid.json).

export default {
  word: 'Sanke',
  about: 'White, with patches of red and small marks of black.',
  base: ['#ffffff', '#f0ebe0', '#e0d8c9'],
  head: '#fffdf8',
  fins: ['#ffffff', '#f3eee4', '#e3dccf'],
  patches: [
    { colors: ['#ff8a66', '#ea4a30', '#bf2f20'], count: [2, 3], size: [0.065, 0.11], along: [0.3, 0.8], across: 0.045 },
    { colors: ['#4a4d57', '#33353d', '#212227'], count: [3, 6], size: [0.02, 0.04], along: [0.28, 0.8], across: 0.075 },
  ],
  crown: { color: '#ea4a30', chance: 0.5, size: [0.03, 0.046] },
};
