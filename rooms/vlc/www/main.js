// rooms/vlc/www/main.js — the VLC room's page: a bar with the shelves and a
// search, the library under it, and the player's stage over or beneath it.
// It only puts the parts together: the library (library/view.js) says what
// the visitor chose, and the stage (player/stage.js) plays it.

import { el, fill } from './ui/dom.js';
import { icon } from './ui/icons.js';
import { Library } from './library/view.js';
import { Stage } from './player/stage.js';

const root = document.getElementById('vlRoom');
const shelves = el('nav', { class: 'vl-shelves', 'aria-label': 'Shelves' });
const search = el('input', { class: 'vl-search', type: 'search', placeholder: 'Search this shelf', 'aria-label': 'Search this shelf',
  hidden: true });
const leave = el('form', { class: 'vl-leave', method: 'post', action: '/vlc/logout' }, [
  el('button', { class: 'vl-key', type: 'submit', title: 'Log out', 'aria-label': 'Log out' }, [icon('leave')]),
]);
const shelf = el('main', { class: 'vl-library' });
const stageRoot = el('section', { class: 'vl-stage', 'aria-label': 'Player' });
fill(root, [
  el('header', { class: 'vl-bar' }, [
    el('span', { class: 'vl-brand' }, [icon('play'), el('span', { text: 'VLC' })]),
    shelves, search, leave,
  ]),
  shelf,
  stageRoot,
]);

const stage = new Stage(stageRoot, { changed: () => library.refresh() });
const library = new Library(shelf, { play: (files, at, where) => stage.play(files, at, where) });

// The bar's tabs follow where the library stands.
function tabs() {
  const tab = (id, words) => el('button', { class: `vl-tab${library.shelf === id ? ' vl-tab-on' : ''}`, type: 'button',
    text: words, onclick: () => { search.value = ''; library.open(id); } });
  fill(shelves, [tab('', 'Start'), ...library.shelves.map((one) => tab(one.id, one.label))]);
  search.hidden = library.shelf === '';
}

const drawLibrary = library.draw.bind(library);
library.draw = () => { drawLibrary(); tabs(); };
search.addEventListener('input', () => library.search(search.value));
library.load();
