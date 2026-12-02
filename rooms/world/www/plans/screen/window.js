// rooms/world/www/plans/screen/window.js — the window that opens at a screen's
// control (a projector, say): what is on the screen, with the buttons and
// sliders for it, and the house's films to choose from: the kinds the
// screen shows, one kind's groups (a series, a film's folder), a group's
// parts and films, or what a search found. Choosing a film closes the
// window: the countdown is on the screen.
//
// Everything it shows of the film is the showing's own state (showing.js),
// looked at a few times a second while the window is open.

import { clear, el } from '../../ui/dom.js';
import { openWindow } from '../../ui/window.js';
import { api } from './api.js';
import { Shelf, credit } from './films.js';
import { COUNTING, ENDED, FAILED, HELD, IDLE, NO_SOUND, PLAYING } from './showing.js';

const ROWS = 200;            // rows of a list that are drawn; a search narrows the rest
const LOOK_SECONDS = 0.25;
const NOT_FETCHED = 'The films of the house could not be fetched. Close this window and try again.';
const STATES = { [COUNTING]: 'Starting…', [PLAYING]: 'On the screen now.', [ENDED]: 'Through to its end.' };

// The screen's own style sheet, fetched with the screen's part of the page.
document.head.append(el('link', { rel: 'stylesheet', href: new URL('./screen.css', import.meta.url).href }));

// 75 -> "1:15", 3700 -> "1:01:40"
function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '–:––';
  const whole = Math.floor(seconds);
  const pair = (number) => String(number).padStart(2, '0');
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole / 60) % 60;
  return hours ? `${hours}:${pair(minutes)}:${pair(whole % 60)}` : `${minutes}:${pair(whole % 60)}`;
}

const count = (films) => (films === 1 ? '1 film' : `${films} films`);

// A row of a list: a button over the whole width with a second, quieter line.
function row(text, more, act, mark = '') {
  return el('li', {}, [el('button', { class: `wd-row ${mark}`, type: 'button', onclick: act }, [
    el('span', { class: 'wd-row-text', text }), more && el('span', { class: 'wd-muted', text: more }),
  ])]);
}

// What is on the screen: its title, how it stands, how long what it runs
// on still lasts (lasts(): a sentence, or ''), and the hands on it.
// Answers {node, show(), close()}.
function onScreen(showing, lasts) {
  // While a finger or the mouse holds the slider it is theirs, and show()
  // leaves it alone. Where they let go is heard on the whole page: a hold
  // may end anywhere, and one that ends where it began changes nothing, so
  // the slider itself would not tell.
  let held = false;
  const release = () => { held = false; };
  window.addEventListener('pointerup', release, true);
  window.addEventListener('pointercancel', release, true);
  const title = el('p', { class: 'wd-screen-title' });
  const from = el('p', { class: 'wd-muted' });
  const says = el('p', { class: 'wd-screen-says', role: 'status' });
  const left = el('p', { class: 'wd-muted' });
  const passed = el('span', { class: 'wd-screen-time' });
  const whole = el('span', { class: 'wd-screen-time' });
  const place = el('input', { type: 'range', class: 'wd-screen-slider', min: 0, max: 0, step: 1, value: 0,
    'aria-label': 'Place in the film' });
  place.addEventListener('pointerdown', () => { held = true; });
  place.addEventListener('input', () => { passed.textContent = clock(Number(place.value)); });
  place.addEventListener('change', () => showing.seek(Number(place.value)));
  const loud = el('input', { id: 'wdScreenLoud', type: 'range', class: 'wd-screen-slider', min: 0, max: 100, step: 1,
    value: Math.round(showing.state.volume * 100) });
  loud.addEventListener('input', () => showing.setVolume(Number(loud.value) / 100));
  const hold = el('button', { class: 'wd-button', type: 'button',
    onclick: () => (showing.state.paused ? showing.go() : showing.pause()) });
  const again = el('button', { class: 'wd-button', type: 'button', text: 'From the start', onclick: () => showing.again() });
  const stop = el('button', { class: 'wd-button wd-quiet', type: 'button', text: 'Take the film off', onclick: () => showing.stop() });
  const hands = el('div', {}, [
    el('div', { class: 'wd-screen-line' }, [passed, place, whole]),
    el('div', { class: 'wd-screen-line' }, [hold, again, stop]),
    el('div', { class: 'wd-screen-line' }, [
      el('label', { for: 'wdScreenLoud', class: 'wd-screen-loud', text: 'Volume' }), loud]),
  ]);

  function show() {
    const { film, phase } = showing;
    title.textContent = film ? film.title : 'Nothing is on the screen.';
    from.textContent = film ? credit(film) : 'Choose a film below.';
    if (phase === HELD || phase === FAILED) says.textContent = showing.sentence;
    else says.textContent = phase === PLAYING && showing.mute ? NO_SOUND : (STATES[phase] || '');
    says.classList.toggle('wd-error', phase === FAILED);
    left.textContent = lasts();
    hands.hidden = phase === IDLE;
    hold.textContent = showing.state.paused ? 'Go on' : 'Pause';
    hold.disabled = phase === ENDED || phase === FAILED;
    const length = showing.length;
    const known = Number.isFinite(length) && length > 0;
    place.disabled = !known;
    place.max = known ? Math.floor(length) : 0;
    whole.textContent = clock(known ? length : NaN);
    if (held) return;
    place.value = known ? Math.floor(showing.position) : 0;
    passed.textContent = clock(film ? showing.position : NaN);
  }

  function close() {
    window.removeEventListener('pointerup', release, true);
    window.removeEventListener('pointercancel', release, true);
  }

  return { node: el('div', { class: 'wd-option' }, [title, from, says, hands, left]), show, close };
}

// The films to choose from. choose(list, at): what is done with a choice.
// Answers {node, start()}: start() fetches what the house has.
function choosing(showing, shows, choose) {
  let offered = [];            // the kinds the house has, of those the screen shows
  let shelf = null;            // the films of the kind one is looking at
  let group = null;            // the group one is looking at
  let found = '';              // the words searched for
  let asked = 0;               // how many kinds were asked for: only the last one's answer is shown
  const kinds = el('div', { class: 'wd-screen-line', role: 'group', 'aria-label': 'The kinds of film' });
  const list = el('ul', { class: 'wd-list' });
  const note = el('p', { class: 'wd-muted' });
  const trouble = el('p', { class: 'wd-error', role: 'alert' });
  const field = el('input', { class: 'wd-field', type: 'search', placeholder: 'Search these films',
    'aria-label': 'Search the films of the house', maxlength: 80, autocomplete: 'off' });

  const filmRow = (film, text, more) => {
    const on = showing.film && showing.film.id === film.id;
    const run = shelf.run(film);
    return row(on ? `▸ ${text}` : text, more, () => choose(run.list, run.at), on ? 'wd-row-on' : '');
  };

  function show() {
    clear(list);
    if (!shelf) return;
    const rows = [];
    if (found) {
      const films = shelf.search(found);
      films.forEach((film) => rows.push(() => filmRow(film, film.title, credit(film))));
      if (films.length === 0) list.append(el('li', { class: 'wd-muted', text: 'No film of this kind fits these words.' }));
    } else if (group) {
      list.append(row(`‹ All ${shelf.label.toLowerCase()}`, '', () => { group = null; show(); }));
      for (const part of group.parts) {
        if (part.name) rows.push(() => el('li', { class: 'wd-list-head', text: part.name }));
        part.films.forEach((film) => rows.push(() => filmRow(film, film.title, '')));
      }
    } else {
      if (shelf.films.length === 0) list.append(el('li', { class: 'wd-muted', text: `The house has no ${shelf.label.toLowerCase()} yet.` }));
      for (const one of shelf.groups) {
        if (!one.name) one.films.forEach((film) => rows.push(() => filmRow(film, film.title, film.part)));
        else if (one.films.length === 1) rows.push(() => filmRow(one.films[0], one.name, ''));
        else rows.push(() => row(`${one.name} ›`, count(one.films.length), () => { group = one; show(); }));
      }
    }
    for (const make of rows.slice(0, ROWS)) list.append(make());
    if (rows.length > ROWS) {
      list.append(el('li', { class: 'wd-muted', text: `… and ${rows.length - ROWS} more. Search to narrow it down.` }));
    }
    const hidden = shelf.hidden === 1 ? ['1 more film is', 'it'] : [`${shelf.hidden} more films are`, 'them'];
    note.textContent = [
      shelf.hidden > 0 ? `${hidden[0]} in a form no browser plays: the Watch room shows ${hidden[1]}.` : '',
      shelf.cut ? 'The house has more of these than this list holds.' : '',
    ].filter(Boolean).join(' ');
  }

  async function open(kind) {
    asked += 1;
    const mine = asked;
    for (const button of kinds.children) button.classList.toggle('wd-main', button.value === kind.id);
    trouble.textContent = '';
    let answer;
    try {
      answer = await api.kind(kind.id);
    } catch (error) {
      if (mine === asked) trouble.textContent = error.sentence || NOT_FETCHED;
      return;
    }
    if (mine !== asked) return;          // another kind was asked for meanwhile: that one is shown
    shelf = new Shelf(answer);
    showing.state.kind = kind.id;        // the next time, the window opens on this kind
    group = null;
    show();
  }

  async function start() {
    let answer;
    try {
      answer = await api.kinds();
    } catch (error) {
      trouble.textContent = error.sentence || NOT_FETCHED;
      return;
    }
    offered = answer.kinds.filter((kind) => shows.includes(kind.id));
    clear(kinds);
    for (const kind of offered) {
      kinds.append(el('button', { class: 'wd-button', type: 'button', value: kind.id,
        text: `${kind.label} (${kind.films})`, onclick: () => open(kind) }));
    }
    if (offered.length === 0 || answer.sentence) trouble.textContent = answer.sentence || 'The house has no films for this screen.';
    const first = offered.find((kind) => kind.id === showing.state.kind && kind.films > 0)
      || offered.find((kind) => kind.films > 0) || offered[0];
    if (first) await open(first);
  }

  field.addEventListener('input', () => { found = field.value.trim(); show(); });
  return { node: el('div', { class: 'wd-option' }, [
    el('p', { class: 'wd-label', text: 'The films of the house' }), kinds, field, trouble, list, note]), start };
}

// Open the window. showing: the screen's (showing.js); shows: the kinds of
// film this screen shows; lasts(): how long what the screen runs on still
// lasts, as a sentence. Answers what ui/window.js answers.
export function openScreen(layer, { showing, shows, lasts }, onclose) {
  let timer = null;
  const now = onScreen(showing, lasts);
  const sheet = openWindow(layer, { title: 'The screen', wide: true,
    onclose: () => { clearInterval(timer); now.close(); onclose(); } });
  const films = choosing(showing, shows, (list, at) => {
    showing.choose(list, at);
    sheet.close();
  });
  sheet.body.append(now.node, films.node);
  now.show();
  timer = setInterval(now.show, LOOK_SECONDS * 1000);
  films.start();
  return sheet;
}
