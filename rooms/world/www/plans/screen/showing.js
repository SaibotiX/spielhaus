// rooms/world/www/plans/screen/showing.js — a showing: what a screen plays,
// from the choice of a film to its end. It decides, at every step of the
// place's clock, whether the film runs, and makes the element that plays it
// follow. It draws nothing (picture.js does) and knows no place: whatever
// screen holds it steps it and tells it when the player comes and goes.
//
// A showing is in one of six phases:
//   idle      nothing is chosen
//   counting  a film was chosen: the countdown runs (the film is fetched
//             meanwhile)
//   playing   the film runs
//   held      the film could run but does not; `why` says why: 'away' (the
//             player is not in the place), 'pause' (the player paused it),
//             'fuel' (what it runs on is empty), 'gesture' (the browser
//             lets no page make sound before a key or a tap)
//   ended     the last film of the list is through
//   failed    the film cannot be played; `trouble` says why
// A film that is held goes on by itself as soon as the reason is gone: the
// player comes back, the container is fed, a key is pressed.
//
// A browser may know only a part of a film. One whose picture it does not
// know it would play as sound alone: that is no film on a screen, and it
// fails like one that will not play at all. One whose sound it does not
// know it plays silently: that goes on, and is said once (`mute`).
//
// What it runs on (`supply`, a container's) pays for the film: one of it
// for every second of film that was played, whoever watched. The showing
// keeps what must outlive a visit in `state`: the list of films, which of
// them is on and where in it, how loud, and the places in the films seen
// last, so that a film chosen again goes on where it was left.

export const IDLE = 'idle';
export const COUNTING = 'counting';
export const PLAYING = 'playing';
export const HELD = 'held';
export const ENDED = 'ended';
export const FAILED = 'failed';

const ZERO = 0.6;            // seconds the countdown's 0 stays
const LINGER = 20;           // seconds "The end" or a failure stays on the screen
const RETRY = 1;             // seconds before a start that failed is tried again
const PLACES = 30;           // films whose place is remembered
const WORTH = 30;            // a place this near to a film's start or end is not kept
const HEARD = 2;             // seconds a film has run before it is asked whether it sounds
const VOLUME = 0.8;
// What a visitor does that a browser may take as leave to make sound.
const GESTURES = ['pointerdown', 'pointerup', 'keydown'];

const SENTENCES = {
  pause: 'Paused.',
  gesture: 'Press a key or tap, and the film goes on.',
  away: 'The film waits.',
};
const NOT_FETCHED = 'The film could not be fetched. Check the connection, then choose it again.';
const NOT_PLAYED = 'This browser cannot play this film. The Watch room can.';
export const NO_SOUND = 'No sound: this browser does not know this film\'s kind of sound. The Watch room does.';

// Whether the element plays sound for the film it holds: true, false, or
// null where the browser does not tell (each tells in its own way, if at all).
function sounds(video) {
  if (typeof video.mozHasAudio === 'boolean') return video.mozHasAudio;
  if (typeof video.webkitAudioDecodedByteCount === 'number') return video.webkitAudioDecodedByteCount > 0;
  return null;
}

export class Showing {
  // video: the element that plays (or a stand-in); address(id):
  // where a film's video is fetched from; state: what is remembered, or {};
  // supply: what the showing runs on, {draw(amount), empty}, or null for a
  // screen that just runs; hungry(): the sentence for an empty supply;
  // count: seconds of countdown; hush(on): asks whatever else of the page
  // sounds to be silent meanwhile; page: what hears the visitor's key or
  // tap; failed(): called once when a film would not play; soundless():
  // called once for a film that plays without its sound.
  constructor({ video, address, state, supply = null, hungry = () => '', count = 5, hush = () => {},
    page = globalThis.window, failed = () => {}, soundless = () => {} }) {
    Object.assign(this, { video, address, state, supply, hungry, count, hush, page, failed, soundless });
    if (!Array.isArray(state.list)) Object.assign(state, { list: [], at: 0, time: 0, paused: false, over: false });
    if (!(state.volume >= 0 && state.volume <= 1)) state.volume = VOLUME;
    this.present = false;      // the player is in the place
    this.left = 0;             // seconds of countdown left
    this.blocked = false;      // the browser wants a key or a tap first
    this.trouble = '';
    this.loaded = '';          // the id of the film the element holds
    this.resume = 0;           // seconds into that film to go on from, once it is known
    this.jump = false;         // a jump inside the film is under way
    this.last = 0;             // the film's time at the last step
    this.ran = 0;              // seconds the film the element holds has run
    this.asked = false;        // whether that film was asked if it sounds
    this.mute = false;         // the browser plays it without its sound
    this.starting = false;
    this.rest = 0;             // seconds until the next try to start
    this.lingered = 0;
    this.loud = false;         // what hush was last told
    this.gesture = () => {
      this.rest = 0;             // begin inside the key or tap itself: some browsers ask for that
      this.wait(false);
      this.follow();
    };
    video.volume = state.volume;
    video.addEventListener('loadedmetadata', () => this.known());
    video.addEventListener('seeked', () => { this.jump = false; this.last = video.currentTime; });
    video.addEventListener('playing', () => {
      // running, a film has a picture if the browser knows its kind at all
      if (!(video.videoWidth > 0)) this.fail();
      else if (!this.jump && !this.resume) this.last = video.currentTime;
    });
    // The element tells its time also while the page is hidden and the
    // place's clock stands: so a film nobody looks at is paid for all the
    // same, and stops when what it runs on is empty.
    video.addEventListener('timeupdate', () => {
      if (this.phase !== PLAYING) return;
      this.played();
      this.follow();
    });
    video.addEventListener('ended', () => this.through());
    video.addEventListener('error', () => this.fail());
  }

  // The film that is on: {id, title, group?, part?}, or null.
  get film() {
    return this.state.list[this.state.at] || null;
  }

  get phase() {
    if (!this.film) return IDLE;
    if (this.trouble) return FAILED;
    if (this.state.over) return ENDED;
    if (this.left > 0) return COUNTING;
    return this.why ? HELD : PLAYING;
  }

  // Why a film that could run does not, or ''.
  get why() {
    if (!this.present) return 'away';
    if (this.state.paused) return 'pause';
    if (this.supply && this.supply.empty) return 'fuel';
    return this.blocked ? 'gesture' : '';
  }

  // The number the countdown shows: from `count` down to 0.
  get counter() {
    return Math.max(0, Math.ceil(this.left - ZERO));
  }

  // What the screen says beside its picture, or ''.
  get sentence() {
    const phase = this.phase;
    if (phase === FAILED) return this.trouble;
    if (phase === ENDED) return 'The end.';
    if (phase !== HELD) return '';
    return this.why === 'fuel' ? this.hungry() : SENTENCES[this.why];
  }

  // Seconds into the film that is on, and how long it is (NaN while that is
  // not known).
  get position() {
    return this.loaded && !this.resume ? this.video.currentTime : this.state.time;
  }

  get length() {
    return this.loaded ? this.video.duration : NaN;
  }

  // Show `list` ([{id, title, ...}]) from the film at `at`: the countdown,
  // then the film, from where it was left when it was seen before.
  choose(list, at = 0) {
    this.keepPlace();
    const kept = (this.state.places || []).find(([id]) => id === list[at].id);
    Object.assign(this.state, { list: list.map(({ id, title, group = '', part = '' }) => ({ id, title, group, part })),
      at, time: kept ? kept[1] : 0, paused: false, over: false });
    this.trouble = '';
    this.left = this.count + ZERO;
    this.loaded = '';
    this.follow();
  }

  // Take the film off the screen.
  stop() {
    this.keepPlace();
    Object.assign(this.state, { list: [], at: 0, time: 0, paused: false, over: false });
    this.trouble = '';
    this.left = 0;
    this.unload();
    this.follow();
  }

  pause() {
    this.state.paused = true;
    this.follow();
  }

  go() {
    this.state.paused = false;
    this.follow();
  }

  // The film that is on, from its start (also after its end, and once more
  // after it would not play).
  again() {
    if (!this.film) return;
    Object.assign(this.state, { time: 0, paused: false, over: false });
    this.trouble = '';
    this.loaded = '';
    this.rest = 0;
    this.follow();
  }

  seek(seconds) {
    if (!this.film || !Number.isFinite(seconds)) return;
    this.state.time = Math.max(0, seconds);
    if (this.video.readyState < 1 || this.loaded !== this.film.id) {
      this.resume = this.state.time;       // the film is not known yet: jump when it is
      return;
    }
    this.resume = 0;
    this.jump = true;
    this.video.currentTime = this.state.time;
  }

  setVolume(volume) {
    this.state.volume = Math.min(Math.max(volume, 0), 1);
    this.video.volume = this.state.volume;
  }

  // The player came into the place, or left it.
  enter() {
    this.present = true;
    this.follow();
  }

  leave() {
    this.present = false;
    this.keepPlace();
    this.follow();
  }

  // The screen is gone (its grid was forgotten): let go of the element. What
  // is remembered stays, so the showing can be taken up again.
  close() {
    this.present = false;
    this.keepPlace();
    this.unload();
    this.follow();
  }

  // One step of the place's clock.
  step(seconds) {
    const phase = this.phase;
    this.rest = Math.max(0, this.rest - seconds);
    if (phase === COUNTING) {
      if (this.present && !this.state.paused) this.left = Math.max(0, this.left - seconds);
    } else if (phase === PLAYING) {
      this.played();
    } else if (phase === ENDED || phase === FAILED) {
      this.lingered += seconds;
      if (this.lingered >= LINGER) this.stop();
    }
    this.follow();
  }

  // While the film runs: what it runs on pays for what was played since the
  // last step, and the place in the film is remembered.
  played() {
    if (this.resume || this.jump) return;      // a jump is under way: its end says where the film is
    const now = this.video.currentTime;
    if (now > this.last) {
      if (this.supply) this.supply.draw(now - this.last);
      this.ran += now - this.last;
    }
    this.last = now;
    this.state.time = now;
    if (!this.asked && this.ran >= HEARD) {
      this.asked = true;
      this.mute = sounds(this.video) === false;
      if (this.mute) this.soundless();
    }
  }

  // Make the element and the page follow the phase.
  follow() {
    const phase = this.phase;
    const running = phase === PLAYING || (phase === COUNTING && this.present && !this.state.paused);
    if (running !== this.loud) {
      this.loud = running;
      this.hush(running);
    }
    if (phase !== IDLE && phase !== FAILED && this.present) this.load();
    if (phase === PLAYING) {
      // An element at its film's end has paused itself, and tells in a moment
      // that the film is through (`ended`). Begun now, it would play the film
      // anew, and the next one would have to wait for that to be undone.
      if (this.video.paused && !this.video.ended && !this.starting && this.rest <= 0) this.begin();
    } else {
      if (!this.video.paused) this.video.pause();
      if (phase !== HELD) this.wait(false);
    }
  }

  // Let the element hold the film that is on.
  load() {
    const film = this.film;
    if (this.loaded === film.id) return;
    this.loaded = film.id;
    this.resume = this.state.time > 0 ? this.state.time : 0;
    this.jump = false;
    this.last = 0;
    this.lingered = 0;
    Object.assign(this, { ran: 0, asked: false, mute: false });
    this.video.src = this.address(film.id);
  }

  unload() {
    this.wait(false);
    this.loaded = '';
    this.resume = 0;
    this.jump = false;
    this.mute = false;
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
  }

  // The element knows the film now: go to where it was left.
  known() {
    if (!this.resume) return;
    const length = this.video.duration;
    const place = Number.isFinite(length) ? Math.min(this.resume, Math.max(0, length - 2)) : this.resume;
    this.resume = 0;
    this.jump = true;
    this.video.currentTime = place;
  }

  begin() {
    this.starting = true;
    let started;
    try {
      started = this.video.play();
    } catch (error) {
      started = Promise.reject(error);
    }
    Promise.resolve(started).then(() => { this.starting = false; }, (error) => {
      this.starting = false;
      this.rest = RETRY;
      // no sound before a key or a tap: wait for one, and begin again at it
      if (error && error.name === 'NotAllowedError' && this.phase === PLAYING) this.wait(true);
    });
  }

  // Begin or end waiting for the visitor's key or tap.
  wait(waiting) {
    if (this.blocked === waiting) return;
    this.blocked = waiting;
    for (const gesture of GESTURES) {
      if (waiting) this.page.addEventListener(gesture, this.gesture, true);
      else this.page.removeEventListener(gesture, this.gesture, true);
    }
  }

  // A film is through: the next one of the list, or the end.
  through() {
    const { state } = this;
    if (!this.film) return;
    state.places = (state.places || []).filter(([id]) => id !== this.film.id);
    state.time = 0;
    if (state.at + 1 < state.list.length) {
      state.at += 1;
    } else {
      state.over = true;
      this.lingered = 0;
    }
    this.follow();
  }

  // The element could not play what it holds.
  fail() {
    if (!this.film || !this.loaded || this.trouble) return;
    const code = this.video.error ? this.video.error.code : 0;
    this.trouble = code === 2 ? NOT_FETCHED : NOT_PLAYED;
    this.lingered = 0;
    this.follow();
    this.failed();
  }

  // Remember where the film that is on stands, unless that is its very
  // start or its end.
  keepPlace() {
    const { state } = this;
    const film = this.film;
    if (!film || state.over) return;
    const places = (state.places || []).filter(([id]) => id !== film.id);
    if (state.time > WORTH && !(state.time > this.video.duration - WORTH)) places.push([film.id, Math.floor(state.time)]);
    state.places = places.slice(-PLACES);
  }
}
