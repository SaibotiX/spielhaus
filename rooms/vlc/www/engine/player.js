// rooms/vlc/www/engine/player.js — plays a film or a song of the house in a
// video element, whichever way it takes: as the file lies in the library
// where the browser knows its kind, and through VLC on the room's server
// where it does not. This is all of the room that plays; the room's page
// is built on it.
//
//   import { attach } from '/vlc/www/engine/player.js';
//   const player = attach(video, { changed: () => ... });
//   await player.open(id, { at: 120 });
//
// The element stays the element: it is paused, played, made louder and
// listened to (`ended`, `timeupdate`, ...) as always. Only two things are
// asked of the player instead: where the film stands (`time`, `length`,
// `seek`), because a film from VLC can lie a fraction of a second beside
// the element's own clock, and anything that needs VLC to begin anew
// (another sound track, a subtitle drawn into the picture: `change`).

import { Refusal, about } from './api.js';
import { remember, ways } from './abilities.js';
import { Direct } from './direct.js';
import { Stream } from './stream.js';

const SENTENCES = {
  login: 'Log in to the VLC room first.',
  no_way: 'This browser cannot play this file, and VLC is not in the room to convert it.',
  no_browser: 'This browser cannot play films that VLC hands over. Try a newer browser.',
  failed: 'This could not be played.',
};
// what a way's failure is called when it is remembered: only these say
// something about the kind of file, and not about the moment
const LEARNT = ['unplayable', 'no_picture', 'no_sound', 'decode', 'kind', 'no_copy', 'full'];

class Player {
  constructor(video, hooks) {
    this.video = video;
    this.hooks = { changed: () => {}, ...hooks };
    this.state = 'idle';         // 'idle', 'opening', 'ready' (the element holds the film) or 'failed'
    this.sentence = '';          // why it failed, for whoever watches
    this.code = '';
    this.info = null;            // what the room says about the file
    this.way = '';               // 'direct', 'copy', 'convert' or 'sound'
    this.choice = { wanted: 'auto', audio: null, drawn: null, height: 720 };
    this.engine = null;
    this.left = [];              // the ways not tried yet
    this.opened = 0;             // counts the films opened: an older one's answers are dropped
    // this player's name for the room, made here and known to nobody else:
    // the room lets a player have one run of VLC at a time
    this.name = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
  }

  // Play the file `id`. at: the film's second to begin at; wanted: 'auto'
  // or one way alone; audio: which sound track; drawn: a subtitle VLC draws
  // into the picture ({track: n} or {file: n}); height: the largest height
  // of a converted picture; info: what the room says about the file, when
  // the page has asked already.
  async open(id, { at = 0, wanted = 'auto', audio = null, drawn = null, height = 720, info = null } = {}) {
    this.close();
    const opened = ++this.opened;
    Object.assign(this, { state: 'opening', sentence: '', code: '', info: null, way: '' });
    this.choice = { wanted, audio, drawn, height };
    this.hooks.changed(this);
    try {
      info = info || await about(id);
    } catch (error) {
      if (opened === this.opened) this.failed(error instanceof Refusal ? error.code : 'failed', error.sentence);
      return;
    }
    if (opened !== this.opened) return;
    this.info = info;
    this.left = ways(info, this.video, this.choice);
    this.begin(at);
  }

  // Try the next way that is left, from the film's second `at`.
  begin(at) {
    const way = this.left.shift();
    if (!way) {
      this.failed(this.code || (this.info.facts ? 'no_browser' : 'no_way'), this.sentence);
      return;
    }
    const opened = this.opened;
    const hooks = {
      failed: (code, sentence) => {
        if (opened !== this.opened || this.way !== way) return;
        if (LEARNT.includes(code)) remember(this.info, way, false);
        if (code === 'lost') remember(this.info, way, false, true);     // VLC loses pictures of this one film
        const stood = this.time;
        const playing = !this.video.paused;
        this.code = code;
        this.sentence = sentence || '';
        this.engine.stop();
        this.engine = null;
        this.begin(Number.isFinite(stood) && stood > 0 ? stood : at);
        // a film that was running goes on running the next way (ending a way pauses the element)
        if (playing && this.engine) this.video.play().catch(() => {});
      },
      proved: () => {
        if (opened === this.opened && this.way === way) remember(this.info, way, true);
      },
      told: () => this.hooks.changed(this),
    };
    this.way = way;
    this.state = 'ready';
    this.engine = way === 'direct' ? new Direct(this.video, this.info, hooks)
      : new Stream(this.video, this.info, { way, ...this.choice, player: this.name }, hooks);
    this.engine.start(at);
    this.hooks.changed(this);
  }

  failed(code, sentence) {
    this.state = 'failed';
    this.code = code;
    this.sentence = sentence || SENTENCES[code] || SENTENCES.failed;
    this.way = '';
    this.hooks.changed(this);
  }

  // Play the same file again from where it stands, with other choices
  // ({wanted, audio, drawn, height}: only what is named changes).
  change(changes) {
    if (!this.info) return;
    const at = this.time;
    const playing = !this.video.paused;
    const info = this.info;
    this.open(info.id, { ...this.choice, ...changes, at: Number.isFinite(at) ? at : 0, info }).then(() => {
      if (playing) this.video.play().catch(() => {});
    });
  }

  // The film's second it stands at, and how long it is (NaN while unknown).
  get time() {
    return this.video.currentTime - (this.engine ? this.engine.shift : 0);
  }

  get length() {
    const told = this.info && this.info.facts ? this.info.facts.length : 0;
    return told > 0 ? told : this.video.duration;
  }

  // The room's sentence while the film waits for its turn (VLC is busy with
  // other players' films), else ''.
  get waiting() {
    return (this.engine && this.engine.waiting) || '';
  }

  // Whether the sound is the film's own, handed on untouched (a run in which
  // VLC draws a subtitle into a film with Opus sound brings none itself).
  get own() {
    return Boolean(this.engine && this.engine.own);
  }

  // Whether the film's time is known, or only believed (a film VLC passes
  // on from a wrapping whose entries the room cannot read).
  get exact() {
    return this.engine ? this.engine.exact : true;
  }

  seek(second) {
    if (!this.engine || !Number.isFinite(second)) return;
    const length = this.length;
    const most = Number.isFinite(length) && length > 1 ? length - 0.5 : second;
    this.video.currentTime = Math.max(0, Math.min(second, most)) + this.engine.shift;
  }

  close() {
    this.opened += 1;
    if (this.engine) this.engine.stop();
    this.engine = null;
    this.state = 'idle';
    this.way = '';
  }
}

// A player for `video`. hooks: {changed(player): what a page shows about
// the playing (its state, its way, its sentence) has changed}.
export function attach(video, hooks = {}) {
  return new Player(video, hooks);
}
