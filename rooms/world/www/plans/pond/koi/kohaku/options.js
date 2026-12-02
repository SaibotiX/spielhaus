// rooms/world/www/plans/pond/koi/kohaku/options.js — the Kohaku, a kind of
// koi: white, with patches of red on its back; the koi most ponds begin with.
// What can be chosen about it: what it is called, its colours (a scale's
// three faces: top, left, right), the patches it may have (how many, how
// large, between which shares of its length from the tail's tip to the nose,
// how far off the middle of its back) and what it may wear on its head. How
// likely it is to come is not said here: that is a pond's own number (its
// stock, in the place's grid.json).

export default {
  word: 'Kohaku',
  about: 'White, with patches of red on its back.',
  base: ['#ffffff', '#f0ebe0', '#e0d8c9'],
  head: '#fffdf8',
  fins: ['#ffffff', '#f3eee4', '#e3dccf'],
  patches: [{ colors: ['#ff8a66', '#ea4a30', '#bf2f20'], count: [2, 4], size: [0.065, 0.12], along: [0.3, 0.8], across: 0.045 }],
  crown: { color: '#ea4a30', chance: 0.55, size: [0.032, 0.05] },
};
