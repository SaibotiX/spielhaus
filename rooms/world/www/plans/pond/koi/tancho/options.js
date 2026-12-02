// rooms/world/www/plans/pond/koi/tancho/options.js — the Tancho, a kind of
// koi: white all over, but for one round red mark on its head, the crane's
// crown. What can be chosen about it: what it is called, its colours (a
// scale's three faces: top, left, right), the patches it may have (how many,
// how large, between which shares of its length from the tail's tip to the
// nose, how far off the middle of its back) and what it may wear on its head.
// How likely it is to come is not said here: that is a pond's own number (its
// stock, in the place's grid.json).

export default {
  word: 'Tancho',
  about: 'White all over, but for one round red mark on its head.',
  base: ['#ffffff', '#f0ebe0', '#e0d8c9'],
  head: '#fffdf8',
  fins: ['#ffffff', '#f3eee4', '#e3dccf'],
  crown: { color: '#e23a25', chance: 1, size: [0.047, 0.054], round: true },
};
