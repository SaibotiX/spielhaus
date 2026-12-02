// rooms/vlc/www/player/stage.js — the player's screen: the picture, what is
// written over it, the controls under it, the sheets beside it, and what
// is played next. It owns the one video element of the page and holds the
// parts together: the engine that plays (engine/player.js), the queue
// (library/queue.js), the subtitles, the equalizer and the picture's looks.
//
// The stage has two forms. Full, it covers the page. As a strip it lies at
// the page's foot with the picture small in its corner, so that the library
// can be gone through while a film or an album plays on.
//
// Where a file stands is told to the room every few seconds while it plays
// and whenever it stops, so that it goes on there on any device; what was
// chosen for it (a subtitle, a sound track) is remembered in this browser.

import { about } from '../engine/api.js';
import { attach } from '../engine/player.js';
import { api, artAddress, placeOnLeaving } from '../api.js';
import { LOOPS, Queue } from '../library/queue.js';
import { choose, chosen, keep, recall } from '../memory.js';
import { clock, el, fill } from '../ui/dom.js';
import { icon } from '../ui/icons.js';
import { Controls } from './controls.js';
import { listen } from './keys.js';
import { TITLES, sheet, wayWords } from './panels.js';
import { Picture, SHAPES, ZOOMS } from './picture.js';
import { Equalizer } from './sound.js';
import { Subtitles } from './subtitles.js';

const TELL_EVERY = 10;       // seconds of playing between two tellings of the place
const QUIET_AFTER = 3500;    // ms without a hand before the controls step back
const TOAST = 6000;          // ms a short notice stays
const RATES = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];

export class Stage {
  // root: the element it fills; changed(): something the page beside the
  // stage shows has changed (where a file stands).
  constructor(root, { changed }) {
    this.root = root;
    this.outside = changed;
    this.video = el('video', { class: 'vl-video', playsinline: true, preload: 'auto' });
    this.player = attach(this.video, { changed: () => this.heard() });
    this.queue = new Queue();
    this.shelf = '';
    this.form = '';              // 'full', 'strip' or '' (nothing is played)
    this.panel = '';
    this.blocked = false;        // the browser wants a key or a tap before it makes sound
    this.over = false;           // the last file played to its end
    this.told = 0;               // the film's second the room was last told
    this.follow = recall('follow', true);
    this.opening = 0;

    this.layer = el('div', { class: 'vl-layer' });
    this.cover = el('div', { class: 'vl-cover', hidden: true });
    this.middle = el('div', { class: 'vl-middle' });
    this.toast = el('p', { class: 'vl-toast', hidden: true, role: 'status' });
    this.frame = el('div', { class: 'vl-frame' }, [this.video, this.cover, this.layer, this.middle, this.toast]);
    this.title = el('h2', { class: 'vl-top-title' });
    this.wayWords = el('p', { class: 'vl-top-way' });
    this.top = el('header', { class: 'vl-top' }, [
      this.key('down', 'Make it small (Esc)', () => this.shape('strip')),
      el('div', { class: 'vl-top-words' }, [this.title, this.wayWords]),
      this.key('close', 'Stop (S)', () => this.stop()),
    ]);
    this.controls = new Controls({ video: this.video, player: this.player, act: (name, value) => this.act(name, value) });
    this.sheetTitle = el('h3', { class: 'vl-panel-title' });
    this.sheetBody = el('div', { class: 'vl-panel-body' });
    this.sheet = el('aside', { class: 'vl-panel', hidden: true }, [
      el('header', { class: 'vl-panel-top' }, [this.sheetTitle, this.key('close', 'Close', () => this.open(''))]),
      this.sheetBody,
    ]);
    this.stripTitle = el('span', { class: 'vl-strip-title' });
    this.stripToggle = this.key('play', 'Play', () => this.act('toggle'));
    this.strip = el('div', { class: 'vl-strip' }, [
      el('button', { class: 'vl-strip-words', type: 'button', title: 'Make it large', onclick: () => this.shape('full') },
        [this.stripTitle]),
      this.stripToggle,
      this.key('next', 'The next one', () => this.act('next')),
      this.key('close', 'Stop', () => this.stop()),
    ]);
    fill(root, [this.frame, this.top, this.controls.root, this.sheet, this.strip]);
    root.hidden = true;

    this.words = new Subtitles(this.layer, { time: () => this.player.time, changed: () => this.drawSheet() });
    this.words.setSize(recall('words', 100));
    this.equalizer = new Equalizer(this.video, recall('equalizer', {}));
    this.looks = new Picture(this.video, this.frame);
    this.video.volume = Math.min(1, Math.max(0, recall('volume', 1)));
    this.video.muted = recall('muted', false);
    this.listenToVideo();
    this.listenToHands();
    listen(document, (name, value) => this.act(name, value), () => this.form !== '');
    this.device();
  }

  key(sign, label, onclick) {
    return el('button', { class: 'vl-key', type: 'button', title: label, 'aria-label': label, onclick }, [icon(sign)]);
  }

  // -- what is played ----------------------------------------------------

  // Play `files` (of one folder, in order) from the one at `at`.
  play(files, at, shelf) {
    this.queue.set(files, at);
    this.shelf = shelf;
    this.shape('full');
    this.begin();
  }

  // Open the file that is on in the queue. fresh: from its start, whatever
  // the room remembers.
  async begin(fresh = false) {
    const file = this.queue.current;
    if (!file) return;
    const opening = ++this.opening;
    this.tell(true);
    this.over = false;
    this.blocked = false;
    this.title.textContent = file.title;
    this.stripTitle.textContent = file.title;
    let info;
    try {
      info = await about(file.id);
    } catch (error) {
      if (opening === this.opening) await this.player.open(file.id);       // the engine says why
      return;
    }
    if (opening !== this.opening) return;
    const kept = chosen(file.id);
    const offer = (info.subtitles || []).find((one) => one.n === kept.subtitle) || null;
    const drawn = offer && (kept.drawn || offer.kind !== 'text') ? offer.drawn : null;
    const place = info.place && !info.place.seen ? info.place.second : 0;
    const at = fresh ? 0 : place;
    this.words.film(info);
    if (offer) this.words.choose(offer.n, Boolean(drawn));
    this.showCover(info);
    await this.player.open(file.id, { at, info, wanted: this.player.choice.wanted, height: recall('height', 720),
      audio: Number.isInteger(kept.audio) ? kept.audio : null, drawn });
    if (opening !== this.opening) return;
    this.told = at;
    this.start();
    if (at > 0) this.say(`Goes on from ${clock(at)}.`, 'From the start', () => this.player.seek(0));
    this.announce(info);
  }

  // A song has no picture of its own: show its cover and its name instead.
  showCover(info) {
    const picture = info.facts ? Boolean(info.facts.picture) : info.kind === 'video';
    this.cover.hidden = picture;
    this.video.classList.toggle('vl-video-unseen', !picture);
    if (picture) return;
    const image = info.picture ? el('img', { class: 'vl-cover-picture', src: artAddress(info.id), alt: '' })
      : el('span', { class: 'vl-cover-sign' }, [icon('song')]);
    fill(this.cover, [image, el('p', { class: 'vl-cover-title', text: info.title })]);
  }

  start() {
    const started = this.video.play();
    if (started && started.catch) {
      started.then(() => { this.blocked = false; this.draw(); }, (error) => {
        // no sound before a key or a tap: say so, and begin at one
        if (error && error.name === 'NotAllowedError') { this.blocked = true; this.draw(); }
      });
    }
  }

  // Go on in the queue by `steps`; ended: the file played to its end.
  go(steps, ended = false) {
    if (!this.queue.move(steps, ended)) {
      if (ended) { this.over = true; this.draw(); }
      return;
    }
    this.begin(ended);
  }

  jump(place) {
    this.queue.at = place;
    this.begin();
  }

  stop() {
    this.tell(true);
    this.opening += 1;
    this.player.close();
    this.queue.set([]);
    this.open('');
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    this.shape('');
    this.outside();
  }

  // Tell the room where the file stands (force: also when little has changed).
  tell(force = false) {
    const file = this.queue.current;
    const time = this.player.time;
    const length = this.player.length;
    if (!file || this.player.state !== 'ready' || !Number.isFinite(time) || !Number.isFinite(length) || length <= 0) return;
    if (!force && Math.abs(time - this.told) < TELL_EVERY) return;
    this.told = time;
    api.place(file.id, Math.max(0, time), length).catch(() => {});
  }

  // The player says something about the playing has changed. One refusal
  // is answered here and not shown: VLC cannot draw a subtitle into this
  // film without losing its sound, so the subtitle is shown as text.
  heard() {
    const { player, words } = this;
    if (player.state === 'failed' && player.code === 'no_drawing' && words.drawn) {
      const offer = words.offered.find((one) => one.n === words.number);
      const sentence = player.sentence;
      this.subtitle(offer && offer.kind === 'text' ? offer.n : null, false);
      this.say(sentence);
      return;
    }
    this.draw();
  }

  // -- what the visitor asks for -------------------------------------------

  act(name, value) {
    const { video, player } = this;
    this.equalizer.wake();
    this.stir();
    if (name === 'toggle') {
      if (this.over) { this.over = false; this.begin(true); } else if (video.paused) this.start(); else video.pause();
    } else if (name === 'seek') player.seek(value);
    else if (name === 'skip') player.seek(player.time + value);
    else if (name === 'next') this.go(1);
    else if (name === 'previous') { if (player.time > 5 || !this.queue.has(-1)) player.seek(0); else this.go(-1); }
    else if (name === 'volume') { video.volume = Math.min(1, Math.max(0, value)); video.muted = false; }
    else if (name === 'louder') { video.volume = Math.min(1, Math.max(0, video.volume + value)); video.muted = false; }
    else if (name === 'mute') video.muted = !video.muted;
    else if (name === 'panel') this.open(this.panel === value ? '' : value);
    else if (name === 'full') this.fullScreen();
    else if (name === 'beside') this.beside();
    else if (name === 'stop') this.stop();
    else if (name === 'back') { if (this.panel) this.open(''); else if (!document.fullscreenElement) this.shape('strip'); }
    else if (name === 'speed') this.speed(value);
    else if (name === 'faster') this.speed(RATES[Math.max(0, Math.min(RATES.length - 1,
      RATES.findIndex((rate) => rate >= video.playbackRate - 0.01) + value))]);
    else if (name === 'subtitle') this.nextSubtitle();
    else if (name === 'track') this.nextTrack();
    else if (name === 'words') this.words.nudge(value);
    else if (name === 'picture') { video.pause(); player.seek(player.time + 1 / 24); }
    else if (name === 'shape') this.say(`Shape: ${this.looks.cycle('aspect', SHAPES) || 'as the film is'}`);
    else if (name === 'crop') this.say(`Cut to: ${this.looks.cycle('crop', SHAPES) || 'nothing'}`);
    else if (name === 'zoom') this.say(`Size: ${this.looks.cycle('zoom', ZOOMS)} ×`);
    else if (name === 'loop') this.loop(LOOPS[(LOOPS.indexOf(this.queue.loop) + 1) % LOOPS.length]);
    else if (name === 'mix') this.mix(!this.queue.mixed);
    else if (name === 'snapshot') this.snapshot();
    this.draw();
  }

  speed(rate) {
    this.video.playbackRate = Math.max(0.25, Math.min(4, rate));
    this.say(`Speed: ${this.video.playbackRate.toFixed(2)} ×`);
    this.drawSheet();
  }

  loop(loop) {
    this.queue.loop = loop;
    this.say({ none: 'It stops after the last one.', all: 'After the last one it begins again.', one: 'This one, again and again.' }[loop]);
    this.drawSheet();
  }

  mix(mixed) {
    this.queue.setMixed(mixed);
    this.say(mixed ? 'In an order drawn by lot.' : 'In the folder\'s own order.');
    this.drawSheet();
  }

  setFollow(follow) {
    this.follow = follow;
    keep('follow', follow);
  }

  way(wanted) {
    this.player.change({ wanted });
  }

  height(height) {
    keep('height', height);
    if (this.player.way === 'convert') this.player.change({ height });
    else this.player.choice.height = height;
    this.drawSheet();
  }

  // Switch to subtitle `number` (null: none); drawn: VLC draws it.
  subtitle(number, drawn = false) {
    const file = this.queue.current;
    const changed = this.words.choose(number, drawn);
    if (file) choose(file.id, { subtitle: number, drawn: this.words.drawn });
    if (changed) this.player.change(changed);
    const offer = this.words.offered.find((one) => one.n === number);
    this.say(offer ? `Subtitle: ${[offer.label, offer.language].filter(Boolean).join(' · ') || number + 1}` : 'Subtitles off.');
  }

  nextSubtitle() {
    const numbers = [null, ...this.words.offered.map((one) => one.n)];
    this.subtitle(numbers[(numbers.indexOf(this.words.number) + 1) % numbers.length]);
  }

  wordsSize(percent) {
    this.words.setSize(percent);
    keep('words', this.words.size);
    this.drawSheet();
  }

  track(number) {
    const file = this.queue.current;
    if (file) choose(file.id, { audio: number });
    this.player.change({ audio: number });
  }

  nextTrack() {
    const tracks = this.player.info && this.player.info.facts ? this.player.info.facts.sound.length : 0;
    if (tracks > 1) this.track(((this.player.choice.audio || 0) + 1) % tracks);
  }

  equalize(what, value) {
    const { equalizer } = this;
    if (what === 'turn') equalizer.turn(value);
    else if (what === 'choose') equalizer.choose(value);
    else if (what === 'preamp') equalizer.setPreamp(value);
    else if (what === 'band') equalizer.setBand(value[0], value[1]);
    keep('equalizer', equalizer.kept);
    if (what !== 'band' && what !== 'preamp') this.drawSheet();
  }

  look(name, value) {
    if (name === 'reset') this.looks.reset();
    else if (name === 'turn') this.looks.turn();
    else this.looks.set(name, value);
    if (name === 'reset' || name === 'mirrored' || name === 'turn') this.drawSheet();
  }

  // The picture as it stands, saved as a file by the browser.
  snapshot() {
    const { video } = this;
    if (!(video.videoWidth > 0)) return;
    const canvas = el('canvas', { width: video.videoWidth, height: video.videoHeight });
    canvas.getContext('2d').drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      if (!blob) return;
      const address = URL.createObjectURL(blob);
      const stamp = new Date().toISOString().slice(0, 19).replace('T', '-').replace(/:/g, '');
      el('a', { href: address, download: `vlcsnap-${stamp}.png` }).click();
      setTimeout(() => URL.revokeObjectURL(address), 10000);
      this.say('The snapshot was saved by your browser.');
    }, 'image/png');
  }

  fullScreen() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else if (this.root.requestFullscreen) this.root.requestFullscreen().catch(() => {});
    else if (this.video.webkitEnterFullscreen) this.video.webkitEnterFullscreen();     // some mobile browsers know only this
  }

  beside() {
    if (document.pictureInPictureElement) document.exitPictureInPicture().catch(() => {});
    else if (this.video.requestPictureInPicture) this.video.requestPictureInPicture().catch(() => {});
  }

  // -- how it looks ----------------------------------------------------------

  // 'full', 'strip', or '' when nothing is played.
  shape(form) {
    this.form = form;
    this.root.hidden = form === '';
    this.root.classList.toggle('vl-stage-full', form === 'full');
    this.root.classList.toggle('vl-stage-strip', form === 'strip');
    document.body.classList.toggle('vl-playing-full', form === 'full');
    document.body.classList.toggle('vl-playing-strip', form === 'strip');
    if (form !== 'full') this.open('');
    this.looks.apply();
    this.stir();
    this.draw();
  }

  open(panel) {
    this.panel = panel;
    this.sheet.hidden = panel === '';
    this.root.classList.toggle('vl-stage-sheet', panel !== '');
    this.drawSheet();
    this.looks.apply();
    this.draw();
  }

  drawSheet() {
    if (!this.panel) return;
    this.sheetTitle.textContent = TITLES[this.panel];
    const held = document.activeElement && this.sheetBody.contains(document.activeElement) && document.activeElement.type === 'range';
    if (held) return;                                // a slider in the visitor's hand is not taken away
    fill(this.sheetBody, sheet(this.panel, this));
  }

  // A short notice over the picture; `more` and `then`: a button beside it.
  say(text, more = '', then = null) {
    clearTimeout(this.toastTimer);
    fill(this.toast, [el('span', { text }), more ? el('button', { class: 'vl-button', type: 'button', text: more,
      onclick: () => { then(); this.toast.hidden = true; } }) : null]);
    this.toast.hidden = false;
    this.toastTimer = setTimeout(() => { this.toast.hidden = true; }, TOAST);
  }

  // Show how things stand.
  draw() {
    if (this.form === '') return;
    const { video, player } = this;
    this.wayWords.textContent = player.state === 'ready' ? wayWords(player) : '';
    // a sheet ends where the controls begin, however many rows they take
    const foot = this.controls.root.offsetHeight;
    if (foot !== this.foot) { this.foot = foot; this.root.style.setProperty('--foot', `${foot}px`); }
    this.controls.update({ hasNext: this.queue.has(1), hasPrevious: true, panel: this.panel,
      full: Boolean(document.fullscreenElement) });
    fill(this.stripToggle, [icon(video.paused ? 'play' : 'pause')]);
    const middle = [];
    if (player.state === 'failed') {
      middle.push(el('p', { class: 'vl-middle-words', role: 'alert', text: player.sentence }));
      if (player.code === 'login') middle.push(el('a', { class: 'vl-button vl-main', href: '/vlc/login', text: 'Log in' }));
      else middle.push(el('button', { class: 'vl-button vl-main', type: 'button', text: 'Try again', onclick: () => this.begin() }));
    } else if (this.over) {
      middle.push(el('p', { class: 'vl-middle-words', text: 'The end.' }));
      middle.push(el('button', { class: 'vl-button vl-main', type: 'button', text: 'Once more', onclick: () => this.act('toggle') }));
    } else if (this.blocked) {
      middle.push(el('button', { class: 'vl-middle-play', type: 'button', 'aria-label': 'Play', onclick: () => this.act('toggle') },
        [icon('play')]));
    } else if (player.state === 'opening' || (!video.paused && video.readyState < 3) || video.seeking) {
      // the film stands still: say why, when it waits for its turn with VLC
      if (player.waiting) middle.push(el('p', { class: 'vl-middle-words', role: 'status', text: player.waiting }));
      middle.push(el('span', { class: 'vl-waiting', role: 'status', 'aria-label': 'One moment' }));
    }
    const shown = middle.map((node) => node.className + node.textContent).join('|');
    if (shown !== this.middleShown) { this.middleShown = shown; fill(this.middle, middle); }
    this.words.write();
  }

  // -- what happens by itself ------------------------------------------------

  listenToVideo() {
    const { video } = this;
    const redraw = () => this.draw();
    for (const name of ['play', 'pause', 'waiting', 'playing', 'seeking', 'seeked', 'progress', 'durationchange', 'ratechange']) {
      video.addEventListener(name, redraw);
    }
    video.addEventListener('timeupdate', () => { this.tell(); this.draw(); });
    video.addEventListener('pause', () => this.tell(true));
    video.addEventListener('loadedmetadata', () => this.looks.apply());
    video.addEventListener('resize', () => this.looks.apply());
    video.addEventListener('volumechange', () => { keep('volume', video.volume); keep('muted', video.muted); this.draw(); });
    video.addEventListener('ended', () => {
      const file = this.queue.current;
      const length = this.player.length;
      if (file && Number.isFinite(length) && length > 0) api.place(file.id, length, length).catch(() => {});
      this.told = 0;
      if (this.follow || this.queue.loop === 'one') this.go(1, true); else { this.over = true; this.draw(); }
      this.outside();
    });
    // the words over the picture follow it more closely than the element tells its time
    const follow = () => { if (this.form !== '' && !video.paused) this.words.write(); requestAnimationFrame(follow); };
    requestAnimationFrame(follow);
    addEventListener('resize', () => this.looks.apply());
    addEventListener('pagehide', () => {
      const file = this.queue.current;
      if (file && this.player.state === 'ready' && this.player.length > 0) placeOnLeaving(file.id, Math.max(0, this.player.time), this.player.length);
    });
    document.addEventListener('fullscreenchange', () => { this.looks.apply(); this.draw(); });
  }

  // The controls step back while a film runs and nobody stirs.
  listenToHands() {
    for (const name of ['pointermove', 'pointerdown', 'keydown']) this.root.addEventListener(name, () => this.stir());
    let tapped = 0;
    this.frame.addEventListener('click', (event) => {
      if (event.target.closest('button, a, .vl-words-line')) return;
      if (this.form === 'strip') { this.shape('full'); return; }
      if (this.panel) { this.open(''); return; }
      const now = Date.now();
      const twice = now - tapped < 320;
      tapped = now;
      if (event.pointerType === 'mouse' || event.pointerType === '') {
        // the first click of two has paused (or played) already: the second takes that back
        this.act('toggle');
        if (twice) this.fullScreen();
        return;
      }
      // a finger: a tap shows the controls, two taps at a side move in the film
      if (!twice) return;
      const box = this.frame.getBoundingClientRect();
      const part = (event.clientX - box.left) / box.width;
      if (part < 0.35) this.act('skip', -10); else if (part > 0.65) this.act('skip', 10); else this.act('toggle');
    });
  }

  stir() {
    this.root.classList.remove('vl-quiet');
    clearTimeout(this.quietTimer);
    this.quietTimer = setTimeout(() => {
      if (this.form === 'full' && !this.panel && !this.video.paused && this.player.state === 'ready') this.root.classList.add('vl-quiet');
    }, QUIET_AFTER);
  }

  // The device's own buttons (a headset, a lock screen) play and pause too.
  device() {
    const session = navigator.mediaSession;
    if (!session) return;
    const set = (name, handler) => { try { session.setActionHandler(name, handler); } catch (error) { /* not known here */ } };
    set('play', () => this.start());
    set('pause', () => this.video.pause());
    set('previoustrack', () => this.act('previous'));
    set('nexttrack', () => this.act('next'));
    set('seekbackward', () => this.act('skip', -10));
    set('seekforward', () => this.act('skip', 10));
    set('seekto', (details) => { if (Number.isFinite(details.seekTime)) this.player.seek(details.seekTime); });
  }

  announce(info) {
    if (!navigator.mediaSession || typeof MediaMetadata === 'undefined') return;
    const tags = (info.facts && info.facts.tags) || {};
    navigator.mediaSession.metadata = new MediaMetadata({ title: tags.title || info.title, artist: tags.artist || '',
      album: tags.album || '', artwork: info.picture ? [{ src: artAddress(info.id) }] : [] });
  }
}
