// rooms/world/www/radio/radio.js — the radio: the music of the house, played
// beside the game. It is no part of the game: it has its own element that
// makes the sound, its own list of songs and its own memory, and it plays on
// whatever the game does (a walk, a duel, a window). Only when something
// else of the page sounds (a film on a screen of the world) is it asked to
// be silent for that long (hush).
//
// The radio is on or off. On, it plays the songs of a list one after the
// other: in the list's order or shuffled, and with `repeat` again from the
// start when the list is through, so that it never stops. A list is
// everything the house has, an artist, an album, or whatever the window
// hands to play(). What it plays, how loud and where it was is remembered
// in this browser (../memory.js), so a radio that was on goes on at the next
// visit. A browser lets no page make sound before the visitor has pressed a
// key or tapped: until then a radio that is on is `waiting`.

import { api } from '../api.js';
import { memory } from '../memory.js';
import { Catalogue } from './catalogue.js';
import { Run } from './order.js';

const RESTART_SECONDS = 3;   // "previous" this far into a song starts the song again
const KEEP_SECONDS = 5;      // how often the place in a song is remembered
const FAILURES = 4;          // songs in a row that would not play before the radio gives up
const VOLUME = 0.8;
const IDS_MAX = 2000;        // songs of a list that are remembered
// What a visitor does that a browser may take as leave to make sound. Which
// of them it takes differs (a touch counts when the finger lifts, a key
// that only shifts does not), so a waiting radio tries at each.
const GESTURES = ['pointerdown', 'pointerup', 'keydown'];

const NO_MUSIC = 'There is no music in the house yet.';
const NOT_FETCHED = 'The music of the house could not be fetched. Try again.';
const NOT_PLAYED = 'The radio could not play these songs: the browser cannot play them, or they could not be fetched.';

export const songAddress = (id) => `/world/api/radio/songs/${id}`;

export class Radio {
  // audio: the element that makes the sound; fetchLibrary(): the server's
  // answer to /world/api/radio; store: {recall, remember}; page: what hears
  // the visitor's first key or tap; session: the browser's media session
  // (the keys of a headset, a locked phone's screen); chance: for shuffling.
  constructor({ audio = new Audio(), fetchLibrary = api.radio, store = memory('world.radio'),
    page = globalThis.window, session = globalThis.navigator?.mediaSession, chance = Math.random } = {}) {
    Object.assign(this, { audio, fetchLibrary, store, page, session, chance });
    this.catalogue = null;     // the music of the house, once fetched
    this.sentence = '';        // what the room says about it (that there is none)
    this.wishes = { open: false, sentence: '' };   // and about wishes (wishes.js)
    this.chosen = 0;           // how often a list was chosen (play)
    this.on = false;
    this.waiting = false;      // on, but the browser wants a key or a tap first
    this.hushed = false;       // on, but silent while something else of the page sounds
    this.trouble = '';         // why the radio went silent by itself
    this.shuffle = false;
    this.repeat = true;
    this.volume = VOLUME;
    this.list = { label: '', songs: [] };
    this.run = new Run(0);
    this.loaded = '';          // the id of the song the element holds
    this.resume = 0;           // seconds into that song to go on from
    this.failures = 0;
    this.kept = {};            // what the browser remembered of the last visit
    this.fresh = true;         // no list yet: the last visit's is still to come back
    this.keptAt = 0;
    this.listeners = new Set();
    this.gesture = () => { if (this.on && this.waiting) this.begin(); };
    audio.preload = 'auto';
    audio.addEventListener('ended', () => this.next());
    audio.addEventListener('error', () => this.failed());
    audio.addEventListener('playing', () => { this.failures = 0; this.wait(false); this.tell('change'); });
    audio.addEventListener('loadedmetadata', () => {
      if (this.resume > 0) audio.currentTime = this.resume;
      this.resume = 0;
      this.tell('time');
    });
    audio.addEventListener('timeupdate', () => {
      if (Math.abs(audio.currentTime - this.keptAt) >= KEEP_SECONDS) this.keep();
      this.tell('time');
    });
    // Paused from outside (a headset pulled out, a call): the radio is off then.
    audio.addEventListener('pause', () => {
      if (this.on && !this.waiting && !this.hushed && !audio.ended && audio.currentTime > 0) this.turn(false);
    });
    page?.addEventListener('pagehide', () => this.keep());
    for (const [action, act] of Object.entries({
      play: () => this.turn(true), pause: () => this.turn(false),
      previoustrack: () => this.previous(), nexttrack: () => this.next(),
      seekto: (details) => this.seek(details.seekTime),
    })) {
      try {
        session?.setActionHandler(action, act);
      } catch (error) { /* a browser that does not know this key */ }
    }
  }

  // heard(what) is called whenever something changed: 'change' (what plays,
  // on or off, a setting, trouble) or 'time' (the place in the song).
  // Answers a function that ends the listening.
  listen(heard) {
    this.listeners.add(heard);
    return () => this.listeners.delete(heard);
  }

  tell(what) {
    for (const heard of this.listeners) heard(what);
  }

  // The song that is on: {id, title, artist, album}, or null.
  get song() {
    return this.list.songs[this.run.song] || null;
  }

  // Seconds into the song that is on, and how long it is (NaN while that
  // is not known). A song the element does not hold yet stands at its start.
  get position() {
    return this.song && this.loaded === this.song.id ? this.audio.currentTime : 0;
  }

  get length() {
    return this.song && this.loaded === this.song.id ? this.audio.duration : NaN;
  }

  // At the page's start: the settings of the last visit, and a radio that
  // was on goes on.
  async start() {
    this.kept = this.store.recall();
    this.shuffle = this.kept.shuffle === true;
    this.repeat = this.kept.repeat !== false;
    this.volume = typeof this.kept.volume === 'number' ? Math.min(Math.max(this.kept.volume, 0), 1) : VOLUME;
    this.audio.volume = this.volume;
    if (this.kept.on === true) await this.turn(true);
  }

  // Fetch the music of the house, again when it was fetched before. A
  // radio that has no list yet gets the one of the last visit back; a list
  // of everything grows with what is new, and the song that is on stays on.
  async load() {
    const answer = await this.fetchLibrary();
    this.catalogue = new Catalogue(answer.library);
    this.sentence = answer.sentence;
    this.wishes = answer.wishes || this.wishes;
    if (this.fresh) {
      this.fresh = false;
      const { list, song, at } = this.kept;
      const songs = list && Array.isArray(list.ids) ? this.catalogue.withIds(list.ids) : [];
      this.adopt(songs.length ? { label: String(list.label || ''), songs, mark: list.mark }
        : this.catalogue.everything(), song);
      if (this.song && this.song.id === song && at > 0) this.resume = at;
    } else if (this.list.all) {
      this.adopt(this.catalogue.everything(), this.song ? this.song.id : '');
    }
    this.tell('change');
  }

  // Take `list` as the list to play from, standing at the song `id` (the
  // first when the list does not have it). The sound is not touched.
  adopt(list, id) {
    const first = Math.max(list.songs.findIndex((song) => song.id === id), 0);
    this.list = list;
    this.run = new Run(list.songs.length, { first, shuffle: this.shuffle, chance: this.chance });
  }

  // Switch the radio on or off.
  async turn(on) {
    if (!on) {
      this.on = false;
      this.wait(false);
      this.audio.pause();
      this.keep();
      this.tell('change');
      return;
    }
    this.trouble = '';
    if (!this.song) {                    // nothing to play yet: look what the house has
      try {
        await this.load();
      } catch (error) {
        this.trouble = error.sentence || NOT_FETCHED;
      }
    }
    if (!this.trouble && !this.song) this.trouble = this.sentence || NO_MUSIC;
    this.on = !this.trouble;
    if (this.on) this.sound();
    else this.tell('change');
  }

  // Play `list` ({label, songs, mark?}) from the song at `place`; without a
  // place from its first song, or from any when the order is a chance one.
  // `mark` is whatever the list's maker wants to know it by again.
  play(list, place = -1) {
    const first = place >= 0 ? place : (this.shuffle ? Math.floor(this.chance() * list.songs.length) : 0);
    this.fresh = false;
    this.chosen += 1;
    this.list = list;
    this.run = new Run(list.songs.length, { first, shuffle: this.shuffle, chance: this.chance });
    this.resume = 0;
    this.failures = 0;
    return this.turn(true);
  }

  // Add songs to the end of the list that is on; the sound is not touched.
  extend(songs) {
    const have = new Set(this.list.songs.map((song) => song.id));
    const more = songs.filter((song) => !have.has(song.id));
    if (more.length === 0) return;
    this.list = { ...this.list, all: false, songs: [...this.list.songs, ...more] };
    this.run.grow(this.list.songs.length);
    this.keep();
    this.tell('change');
  }

  // Let the element hold the song that is on and, when the radio is on,
  // play it.
  sound() {
    const { audio, song } = this;
    if (!song) return;
    if (this.loaded !== song.id) {
      this.loaded = song.id;
      audio.src = songAddress(song.id);
      if (this.session && typeof MediaMetadata === 'function') {
        this.session.metadata = new MediaMetadata({ title: song.title, artist: song.artist, album: song.album });
      }
    }
    if (this.on) this.begin();
    this.keep();
    this.tell('change');
  }

  begin() {
    if (this.hushed) return;
    const started = this.audio.play();
    if (!started) return;
    started.catch((error) => {
      // no sound before a key or a tap: wait, and begin again at each one
      if (error.name !== 'NotAllowedError' || !this.on || this.waiting) return;
      this.wait(true);
      this.tell('change');
    });
  }

  // Be silent while something else of the page sounds, and go on after it:
  // the radio stays on, with its song and its place in it.
  hush(on) {
    if (this.hushed === on) return;
    this.hushed = on;
    if (on) this.audio.pause();
    else if (this.on) this.begin();
    this.tell('change');
  }

  // Begin or end waiting for the visitor's key or tap.
  wait(waiting) {
    if (this.waiting === waiting) return;
    this.waiting = waiting;
    for (const gesture of GESTURES) {
      if (waiting) this.page.addEventListener(gesture, this.gesture, true);
      else this.page.removeEventListener(gesture, this.gesture, true);
    }
  }

  // The next song. When the list is through and nothing repeats, the radio
  // switches itself off and stands at the list's first song again.
  next() {
    this.resume = 0;
    if (this.run.next(this.repeat) >= 0) {
      this.sound();
      return;
    }
    this.loaded = '';
    this.turn(false);
  }

  // The song before; well into a song, that song from its start.
  previous() {
    if (this.audio.currentTime > RESTART_SECONDS) {
      this.audio.currentTime = 0;
      return;
    }
    this.resume = 0;
    this.run.previous(this.repeat);
    this.sound();
  }

  // A song would not play: go on with the next one, and give up when
  // several in a row would not. Asking the room once more then sends a
  // visitor whose login ran out to the login (api.js).
  failed() {
    if (!this.on) return;
    this.failures += 1;
    if (this.failures < Math.min(FAILURES, this.list.songs.length)) {
      this.resume = 0;
      this.run.next(true);
      this.sound();
      return;
    }
    this.failures = 0;
    this.loaded = '';
    this.turn(false);
    this.trouble = NOT_PLAYED;
    this.tell('change');
    this.fetchLibrary().catch(() => {});
  }

  seek(seconds) {
    if (Number.isFinite(seconds)) this.audio.currentTime = seconds;
  }

  setVolume(volume) {
    this.volume = Math.min(Math.max(volume, 0), 1);
    this.audio.volume = this.volume;
    this.keep();
    this.tell('change');
  }

  setShuffle(shuffle) {
    this.shuffle = shuffle;
    this.run.setShuffle(shuffle);
    this.keep();
    this.tell('change');
  }

  setRepeat(repeat) {
    this.repeat = repeat;
    this.keep();
    this.tell('change');
  }

  // Remember how things stand. While the list of the last visit has not
  // come back yet, it is kept as it was, with its song.
  keep() {
    const { song, list } = this;
    this.keptAt = this.audio.currentTime || 0;
    const playing = this.fresh ? { list: this.kept.list, song: this.kept.song, at: this.kept.at } : {
      list: list.all ? { all: true } : { label: list.label, ...(list.mark ? { mark: list.mark } : {}),
        ids: list.songs.slice(0, IDS_MAX).map((one) => one.id) },
      song: song ? song.id : '',
      at: song && this.loaded === song.id ? Math.floor(this.resume || this.keptAt) : 0,
    };
    this.store.remember({ on: this.on, shuffle: this.shuffle, repeat: this.repeat, volume: this.volume, ...playing });
  }
}
