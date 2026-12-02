// rooms/world/www/radio/panel.js — the radio's panel: the switch, the song
// that is on with its buttons and sliders, the order, a field for a wish,
// and the music of the house to choose from. Everything it shows is the
// radio's own state (radio.js) and the wish's (wishes.js), drawn anew
// whenever the radio says that something changed; the panel keeps nothing
// of its own but where in the music one is looking.
//
// A panel is filled into whatever element it is handed, and knows nothing of
// what frames it: the phone's Radio app shows it (apps/radio).

import { clear, el } from '../ui/dom.js';
import { credit, UNKNOWN_ARTIST } from './catalogue.js';

const ROWS = 200;            // rows of a list that are drawn; a search narrows the rest
const WAITING = 'The radio starts with your next key or tap: a browser lets no page make sound before that.';
const HUSHED = 'The radio is silent while a film is showing, and goes on after it.';
const CHOOSING = 'The AI is choosing…';

// The radio's own style sheet, fetched with the radio's part of the page.
document.head.append(el('link', { rel: 'stylesheet', href: new URL('./radio.css', import.meta.url).href }));

// 75 -> "1:15", 3700 -> "1:01:40"
function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '–:––';
  const whole = Math.floor(seconds);
  const pair = (number) => String(number).padStart(2, '0');
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor(whole / 60) % 60;
  return hours ? `${hours}:${pair(minutes)}:${pair(whole % 60)}` : `${minutes}:${pair(whole % 60)}`;
}

const count = (songs) => (songs === 1 ? '1 song' : `${songs} songs`);

// A row of a list: a button over the whole width with a second, quieter line.
function row(text, more, act, mark = '') {
  return el('li', {}, [el('button', { class: `wd-radio-row ${mark}`, type: 'button', onclick: act }, [
    el('span', { class: 'wd-radio-row-text', text }), more && el('span', { class: 'wd-muted', text: more }),
  ])]);
}

// The music of the house: a search field and, below it, the artists, one
// artist's albums and songs, or what the search found. Answers {node,
// show()}: show() draws it anew.
function music(radio) {
  let artist = null;         // the artist one is looking at
  let found = '';            // the words searched for
  const list = el('ul', { class: 'wd-radio-list' });
  const field = el('input', { class: 'wd-field', type: 'search', placeholder: 'Search the music',
    'aria-label': 'Search the music of the house', maxlength: 80, autocomplete: 'off' });

  const songRow = (songs, place, label, more) => {
    const song = songs[place];
    const on = radio.song && radio.song.id === song.id;
    return row(on ? `▸ ${song.title}` : song.title, more, () => radio.play({ label, songs }, place),
      on ? 'wd-radio-on' : '');
  };

  function show() {
    const catalogue = radio.catalogue;
    clear(list);
    if (!catalogue) return;
    const rows = [];
    if (found) {
      const songs = catalogue.search(found);
      songs.forEach((song, place) => rows.push(() => songRow(songs, place, `Search: ${found}`, credit(song))));
      if (songs.length === 0) list.append(el('li', { class: 'wd-muted', text: 'Nothing in the house fits these words.' }));
    } else if (artist) {
      const all = catalogue.ofArtist(artist);
      list.append(row('‹ All artists', '', () => { artist = null; show(); }),
        row(`Play all of ${all.label}`, count(all.songs.length), () => radio.play(all)));
      for (const album of artist.albums) {
        const { label, songs } = catalogue.ofAlbum(artist, album);
        rows.push(() => el('li', { class: 'wd-radio-album', text: album.name || 'Songs' }));
        songs.forEach((song, place) => rows.push(() => songRow(songs, place, label, '')));
      }
    } else {
      const everything = catalogue.everything();
      if (everything.songs.length) list.append(row('Play everything', count(everything.songs.length), () => radio.play(everything)));
      else list.append(el('li', { class: 'wd-muted', text: radio.sentence }));
      for (const one of catalogue.artists) {
        const songs = one.albums.reduce((sum, album) => sum + album.songs.length, 0);
        rows.push(() => row(`${one.name || UNKNOWN_ARTIST} ›`, count(songs), () => { artist = one; show(); }));
      }
    }
    for (const make of rows.slice(0, ROWS)) list.append(make());
    if (rows.length > ROWS) {
      list.append(el('li', { class: 'wd-muted', text: `… and ${rows.length - ROWS} more. Search to narrow it down.` }));
    }
  }

  field.addEventListener('input', () => { found = field.value.trim(); show(); });
  return { node: el('div', { class: 'wd-option' }, [
    el('p', { class: 'wd-label', text: 'The music of the house' }), field, list]), show };
}

// The wish: a field for what one would like to hear, and what became of
// the last wish. Answers {node, show()}.
function wishing(radio, wishes) {
  const field = el('input', { class: 'wd-field wd-radio-wish', type: 'text', maxlength: 200, autocomplete: 'off',
    placeholder: 'Piano music, something calm, …', 'aria-label': 'What would you like to hear?' });
  const ask = el('button', { class: 'wd-button wd-main', type: 'submit', text: 'Ask' });
  const form = el('form', { class: 'wd-radio-line' }, [field, ask]);
  const about = el('p', { class: 'wd-muted' });
  const became = el('div', { role: 'status' });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const text = field.value.trim();
    if (!text || !radio.wishes.open) return;
    field.value = '';
    wishes.ask(text);
  });

  function show() {
    const wish = wishes.wish;
    field.disabled = !radio.wishes.open;
    ask.disabled = !radio.wishes.open;
    about.textContent = radio.wishes.sentence;
    clear(became);
    if (!wish) return;
    const line = (text, mark = 'wd-muted') => text && became.append(el('p', { class: mark, text }));
    line(`“${wish.text}”`, 'wd-radio-wished');
    line(wish.state === 'asking' ? CHOOSING : wish.line, '');
    wish.fetches.forEach((sentence) => line(sentence));
    line(wish.sentence, wish.state === 'failed' ? 'wd-error' : 'wd-muted');
    const buttons = [
      wish.waiting.length > 0 && el('button', { class: 'wd-button', type: 'button',
        text: `Play what arrived (${count(wish.waiting.length)})`, onclick: () => wishes.playWaiting() }),
      el('button', { class: 'wd-button wd-quiet', type: 'button',
        text: wishes.busy ? 'Forget this wish' : 'Clear', onclick: () => wishes.forget() }),
    ];
    became.append(el('div', { class: 'wd-radio-line' }, buttons));
  }

  return { node: el('div', { class: 'wd-option' }, [
    el('p', { class: 'wd-label', text: 'A wish' }), form, about, became]), show };
}

// Fill `body` with the panel. Answers {show(), hide()}: show() when the panel
// comes into sight (it follows the radio from then on, and looks at the
// house's music as it is now), hide() when it leaves it.
export function radioPanel(body, radio, wishes) {
  let stop = () => {};

  const power = el('input', { id: 'wdRadioOn', type: 'checkbox', class: 'wd-check' });
  power.addEventListener('change', () => radio.turn(power.checked));
  const title = el('p', { class: 'wd-radio-title' });
  const by = el('p', { class: 'wd-radio-by' });
  const from = el('p', { class: 'wd-muted' });
  const note = el('p', { class: 'wd-muted', role: 'status' });
  const trouble = el('p', { class: 'wd-error', role: 'alert' });

  let dragging = false;
  const passed = el('span', { class: 'wd-radio-time' });
  const whole = el('span', { class: 'wd-radio-time' });
  const place = el('input', { type: 'range', class: 'wd-radio-slider', min: 0, max: 0, step: 1, value: 0,
    'aria-label': 'Place in the song' });
  place.addEventListener('input', () => { dragging = true; passed.textContent = clock(Number(place.value)); });
  place.addEventListener('change', () => { dragging = false; radio.seek(Number(place.value)); });

  const loud = el('input', { id: 'wdRadioLoud', type: 'range', class: 'wd-radio-slider', min: 0, max: 100, step: 1,
    value: 0 });
  loud.addEventListener('input', () => radio.setVolume(Number(loud.value) / 100));

  const order = (value, text) => {
    const choice = el('input', { type: 'radio', name: 'wdRadioOrder', class: 'wd-check', value });
    choice.addEventListener('change', () => radio.setShuffle(value === 'shuffle'));
    return { choice, label: el('label', { class: 'wd-check-label' }, [choice, el('span', { text })]) };
  };
  const inOrder = order('order', 'In order');
  const shuffled = order('shuffle', 'Shuffle');
  const repeat = el('input', { type: 'checkbox', class: 'wd-check' });
  repeat.addEventListener('change', () => radio.setRepeat(repeat.checked));

  const press = (text, act) => el('button', { class: 'wd-button', type: 'button', text, onclick: act });
  const house = music(radio);
  const wish = wishing(radio, wishes);

  // The place in the song: the slider and the two times beside it.
  function time() {
    const length = radio.length;
    const known = Number.isFinite(length) && length > 0;
    place.disabled = !known;
    place.max = known ? Math.floor(length) : 0;
    whole.textContent = clock(known ? length : NaN);
    if (dragging) return;
    place.value = known ? Math.floor(radio.position) : 0;
    passed.textContent = clock(radio.song ? radio.position : NaN);
  }

  function draw() {
    const { song, list } = radio;
    power.checked = radio.on;
    title.textContent = song ? song.title : 'Nothing is chosen yet.';
    by.textContent = song ? credit(song) : '';
    from.textContent = song ? `Song ${list.songs.indexOf(song) + 1} of ${list.songs.length} · ${list.label}` : '';
    note.textContent = radio.waiting ? WAITING : (radio.on && radio.hushed ? HUSHED : '');
    trouble.textContent = radio.trouble;
    loud.value = Math.round(radio.volume * 100);
    inOrder.choice.checked = !radio.shuffle;
    shuffled.choice.checked = radio.shuffle;
    repeat.checked = radio.repeat;
    time();
    wish.show();
    house.show();
  }

  body.append(
    el('div', { class: 'wd-option' }, [
      el('label', { for: 'wdRadioOn', class: 'wd-label wd-check-label' }, [power, el('span', { text: 'Radio on' })]),
      title, by, from,
      el('div', { class: 'wd-radio-line' }, [passed, place, whole]),
      el('div', { class: 'wd-radio-line' }, [
        press('Previous', () => radio.previous()), press('Next', () => radio.next())]),
      el('div', { class: 'wd-radio-line' }, [
        el('label', { for: 'wdRadioLoud', class: 'wd-radio-loud', text: 'Volume' }), loud]),
      note, trouble,
    ]),
    el('div', { class: 'wd-option wd-radio-line', role: 'group', 'aria-label': 'The order of the songs' }, [
      inOrder.label, shuffled.label,
      el('label', { class: 'wd-check-label', title: 'Start again when the list is through, so that the radio never stops' },
        [repeat, el('span', { text: 'Repeat' })]),
    ]),
    wish.node,
    house.node,
  );

  return {
    show() {
      stop();
      stop = radio.listen((what) => (what === 'time' ? time() : draw()));
      draw();
      // the music as it is now: what came into the house since the last look shows up
      radio.load().catch((error) => { trouble.textContent = error.sentence || ''; });
    },
    hide() {
      stop();
      stop = () => {};
    },
  };
}
