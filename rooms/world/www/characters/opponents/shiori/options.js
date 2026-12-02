// rooms/world/www/characters/opponents/shiori/options.js — Shiori (栞,
// "bookmark"), who keeps the place in every book of the reading glade. What
// can be chosen about it: its colours, the room it takes, and what it says.

export default {
  name: 'Shiori',
  radius: 0.45,        // tiles: how close a walker can come
  body: ['#7fd6c2', '#3fa893', '#2a7a6b'],      // the lower book's top, left, right
  pages: ['#fffaf0', '#f1e3c0', '#d9c69a'],     // the upper book
  head: ['#a8e8d8', '#62c2ad', '#3d9684'],      // the cube it looks out of
  ribbon: ['#f58a72', '#e85d43', '#a93a37'],    // the little tribar it wears as a tassel
  eye: '#22313c',
  // What it says. `greeting` opens the first meeting, `again` every later
  // one; `thinking` is said while it makes up its questions.
  lines: {
    greeting: 'Sssh. This is the reading glade, and I am Shiori: I keep your place in every book. Sit down and read with me.',
    again: 'You are back. The book lies open where you left it.',
    thinking: 'Let me turn those pages over in my mind. I will ask you about them in a moment.',
    win: 'You read it, and you understood it. I have put a ribbon where you stopped.',
    lose: 'Not quite. Those pages have more to tell you: read them once more and come back.',
    unasked: 'There is nobody I could have the questions from today, so I take your word for it. The ribbon is where you stopped.',
  },
};
