// rooms/world/www/characters/wildlife/cubeling/options.js — the cubeling, a
// small animal of the meadows. What can be chosen about it: its pace, how far
// it strays, the room it takes, its colours.

export default {
  name: 'Cubeling',
  speed: 1.5,          // tiles per second
  radius: 0.2,         // tiles
  roam: 2.5,           // tiles it may stray from where it stands, per stroll
  body: ['#fff3c4', '#ffd98a', '#f2b45a'],   // the cube's top, left, right
  ear: '#f2b45a',
  eye: '#22313c',
};
