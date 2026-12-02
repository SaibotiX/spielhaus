// rooms/world/www/characters/opponents/futamata/options.js — Futamata (二股,
// "forked in two"), who keeps the way into the grove of words. What can be
// chosen about it: its colours, the room it takes, and what it says.

export default {
  name: 'Futamata',
  radius: 0.45,        // tiles: how close a walker can come
  body: ['#8f83ff', '#4a3db8'],                 // the fork's bright and dark side
  head: ['#b3aaff', '#7566f2', '#4a3db8'],      // the cube's top, left, right
  crown: ['#ffe08a', '#ffc94d', '#d99a1f'],     // the little tribar it wears
  eye: '#ffffff',
  pupil: '#22313c',
  // What it says. `greeting` opens every meeting; `question` invites the
  // player to tell something (only shown when the AI may be used).
  lines: {
    greeting: 'Halt. Two legs carry me, or is it three? No matter: nobody enters the grove of words without a duel.',
    question: 'But first, tell me: what is on your mind today? Were you able to read a book?',
    win: 'Well fought. The grove is open to you. Take this badge for your chronicles.',
    lose: 'Not yet. The words slipped away from you. Come back when you are ready.',
    again: 'You again? The grove is yours already. But I never refuse a duel.',
  },
};
