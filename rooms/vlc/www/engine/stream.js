// rooms/vlc/www/engine/stream.js — plays a film that VLC hands over: the
// room's server runs VLC on it and the page fetches what VLC makes of it,
// piece by piece, into the browser's own player (its Media Source).
//
// The pieces carry the film's own time, so the element shows the film's
// time and length as it does for a file. What is fetched is kept ahead of
// where the film stands (AHEAD seconds; VLC is faster than a film is
// watched, and the room holds it back once the page has enough), so a slow
// moment of the server or of the connection is not seen. A jump to
// somewhere that is not fetched yet ends the run of VLC and starts another
// one there: that is the one thing here that takes a moment.
//
// The room is made for a server with few cores, and VLC can do only so
// much at once. When another player's film needs VLC while this one has
// enough fetched, the room ends this one's run; the film plays on from
// what is fetched, and a new run is asked for when more is needed. When the
// room says VLC is busy with other films ("busy"), the page asks again every
// few seconds until its turn comes, and `waiting` holds the room's sentence
// for whoever watches.
//
// A film that was begun stays where it is in the browser's memory; what
// lies far behind is let go, so a long film does not fill it.
//
// A browser stops for good at a hole in what it holds, however small, even
// with minutes of film fetched behind it: where a film's own sound has a
// hole, or where two runs of VLC meet a picture apart. So the film is
// watched while it plays, and stepped over such a hole when it stands at
// one (`heal`).

import { Refusal, ask, end, pull } from './api.js';
import { sourceClass, takes } from './abilities.js';

const AHEAD = { copy: 90, convert: 45, sound: 150 };   // seconds kept fetched beyond where the film stands
const NEAR = { copy: 20, convert: 5, sound: 40 };      // a jump this little beyond what is fetched is waited for
const BEHIND = 45;           // seconds kept behind where the film stands
const LOOK = 400;            // ms between two looks at how much is fetched
const ALIVE = 20000;         // ms between two signs of life while nothing is fetched
const TRIES = 5;             // times a piece is asked for again when the room cannot be reached
const TURN = 2500;           // ms between two tries while VLC is busy with other films
const HOLE_MOST = 4;         // seconds of a hole in what is fetched that the film is stepped over
const HOLE_LOOK = 500;       // ms between two looks for a hole the film stands at

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function once(target, name) {
  return new Promise((resolve) => target.addEventListener(name, resolve, { once: true }));
}

export class Stream {
  // video: the element; info: what the room says about the file; choice:
  // {way: 'copy', 'convert' or 'sound', audio, drawn, height, player: the
  // name of the player this is part of}; hooks: {failed(code, sentence): it
  // does not play this way, proved(): it does, told(): what is known about
  // the run has changed}.
  constructor(video, info, choice, hooks) {
    Object.assign(this, { video, info, choice, hooks });
    this.turn = 0;               // counts the runs of VLC: a piece of an older run is dropped
    this.buffers = {};           // 'v' and 'a': the browser's buffers
    this.types = {};
    this.session = '';
    this.shift = 0;              // seconds the pieces lie later than the film's time
    this.exact = true;           // whether the film's time is known, or only believed
    this.wanted = null;          // the film's second to stand at once pieces have come
    this.next = null;            // a jump that waits for the one under way
    this.jumping = false;
    this.finished = false;       // VLC has handed over the film's end
    this.stopped = false;
    this.proven = false;
    this.most = Infinity;        // seconds ahead the browser's memory was found to hold
    this.waiting = '';           // the room's sentence while this film waits for its turn
    this.holes = 0;              // holes in what was fetched that the film was stepped over
    this.onseeking = () => this.sought();
    this.onerror = () => this.fail('decode');
    this.onplaying = () => {
      if (!this.proven) { this.proven = true; this.hooks.proved(); }
    };
  }

  async start(at) {
    const Source = sourceClass();
    this.source = new Source();
    if (typeof MediaSource === 'undefined') this.video.disableRemotePlayback = true;   // the managed kind asks for it
    this.address = URL.createObjectURL(this.source);
    this.video.src = this.address;
    await once(this.source, 'sourceopen');
    if (this.stopped) return;
    const length = this.info.facts.length;
    if (length > 0) this.source.duration = length;
    this.video.addEventListener('seeking', this.onseeking);
    this.video.addEventListener('error', this.onerror);
    this.video.addEventListener('playing', this.onplaying);
    this.watch = setInterval(() => this.heal(), HOLE_LOOK);
    this.run(at);
  }

  // The film stands, though it is to play, at the edge of a hole in what is
  // fetched, with film fetched beyond it: step over the hole.
  heal() {
    const { video } = this;
    if (this.stopped || video.paused || video.seeking || video.readyState >= 3 || this.wanted !== null) return;
    const at = video.currentTime;
    const ready = video.buffered;
    for (let i = 0; i < ready.length; i += 1) {
      const begins = ready.start(i);
      if (begins <= at + 0.05) continue;
      if (begins - at > HOLE_MOST || ready.end(i) - begins < 0.3) return;
      this.holes += 1;
      this.placing = true;
      video.currentTime = begins + 0.01;
      this.hooks.told();
      return;
    }
  }

  // One run of VLC, from the film's second `at`. adding: its pieces add to
  // what is fetched, and the film stays where it stands.
  async run(at, adding = false) {
    const turn = ++this.turn;
    this.cancel = new AbortController();
    this.wanted = adding ? null : at;
    this.finished = false;
    try {
      const begun = await this.begun(at, turn);
      if (!begun) return;
      this.session = begun.session;
      let number = 0;
      for (;;) {
        await this.room(turn);
        if (turn !== this.turn) return;
        number += 1;
        const { told, bytes } = await this.fetched(begun.session, number);
        if (turn !== this.turn) return;
        if (told.tracks) this.meet(told.tracks);
        let offset = 0;
        for (const [kind, size] of told.parts || []) {
          await this.append(kind.toLowerCase(), bytes.subarray(offset, offset + size), turn);
          if (turn !== this.turn) return;
          offset += size;
        }
        if (told.state === 'ended') this.finished = true;
        this.stand();
        if (told.state === 'ended') { await this.end(turn); return; }
        if (told.state === 'failed' && told.why === 'closed') throw new Refusal(410, 'closed', '');
        if (told.state === 'failed') { this.fail(told.why || 'engine'); return; }
      }
    } catch (error) {
      if (turn !== this.turn || (error && error.name === 'AbortError')) return;
      if (error instanceof Refusal && error.code === 'closed') {
        // the room ended the run (another player's film needed VLC, or this
        // page was silent too long): go on from where the pieces end. That
        // says nothing against this way of playing.
        this.session = '';
        this.again();
        return;
      }
      this.fail(error instanceof Refusal ? error.code : 'broken', error instanceof Refusal ? error.sentence : '');
    }
  }

  // Ask the room for a run from the film's second `at`: what it answers,
  // or null when this turn is over. While VLC is busy with other players'
  // films it is asked again and again.
  async begun(at, turn) {
    const { way, audio, drawn, height, player } = this.choice;
    for (;;) {
      try {
        const begun = await ask('POST', 'sessions', { id: this.info.id, mode: way === 'convert' ? 'convert' : 'copy',
          at, audio, drawn, height, player, takes: takes() }, this.cancel.signal);
        this.wait('');
        if (turn !== this.turn) { end(begun.session); return null; }
        return begun;
      } catch (error) {
        if (!(error instanceof Refusal) || error.code !== 'busy') { this.wait(''); throw error; }
        this.wait(error.sentence || 'VLC is busy with other films just now.');
        await sleep(TURN);
        if (turn !== this.turn) return null;
      }
    }
  }

  wait(sentence) {
    if (this.waiting === sentence) return;
    this.waiting = sentence;
    this.hooks.told();
  }

  // Fetch one answer; an answer that did not arrive is asked for again.
  async fetched(session, number) {
    for (let tried = 1; ; tried += 1) {
      try {
        return await pull(session, number, this.cancel.signal);
      } catch (error) {
        if (!(error instanceof Refusal) || error.code !== 'down' || tried >= TRIES) throw error;
        await sleep(400 * 2 ** tried);
      }
    }
  }

  // Wait until more of the film is wanted.
  async room(turn) {
    let quiet = 0;
    for (;;) {
      if (turn !== this.turn) return;
      const at = this.wanted !== null ? this.wanted + this.shift : this.video.currentTime;
      if (this.until(at) - at < Math.min(AHEAD[this.choice.way], this.most)) return;
      await sleep(LOOK);
      quiet += LOOK;
      if (quiet % 10000 < LOOK) this.forget();
      if (quiet >= ALIVE && this.session) {
        quiet = 0;
        ask('POST', `sessions/${this.session}/alive`).catch(() => {});
      }
    }
  }

  // The second up to which the film is fetched without a gap from `at`.
  until(at) {
    const ready = this.video.buffered;
    for (let i = 0; i < ready.length; i += 1) {
      if (ready.start(i) - 0.25 <= at && at <= ready.end(i) + 0.25) return ready.end(i);
    }
    return at;
  }

  // The first answer of a run says what its pieces are.
  meet(tracks) {
    this.shift = tracks.shift || 0;
    this.exact = Boolean(tracks.exact);
    this.first = tracks.first || 0;
    // VLC's sound is always AAC: an Opus sound is the film's own, handed on by the room
    this.own = /opus/i.test(tracks.a || '');
    for (const kind of ['v', 'a']) {
      const type = tracks[kind];
      if (!type) continue;
      if (!this.buffers[kind]) this.buffers[kind] = this.source.addSourceBuffer(type);
      else if (this.types[kind] !== type) this.buffers[kind].changeType(type);
      this.types[kind] = type;
    }
    this.hooks.told();
  }

  async append(kind, bytes, turn) {
    const buffer = this.buffers[kind];
    if (!buffer || bytes.length === 0) return;
    for (;;) {
      if (buffer.updating) await once(buffer, 'updateend');
      if (turn !== this.turn) return;
      try {
        buffer.appendBuffer(bytes);
        await once(buffer, 'updateend');
        return;
      } catch (error) {
        if (error.name !== 'QuotaExceededError') throw new Refusal(0, 'broken', '');
        // The browser's memory for the film is full: that is enough fetched
        // for now. Remember how much that was, let go of what was watched,
        // and offer the piece again when the film has moved on.
        const at = this.video.currentTime;
        this.most = Math.max(3, (this.until(at) - at) * 0.8);
        await this.forget(4);
        await sleep(1000);
      }
    }
  }

  // Let go of what lies more than `behind` seconds behind where the film stands.
  async forget(behind = BEHIND) {
    const edge = this.video.currentTime - behind;
    for (const buffer of Object.values(this.buffers)) {
      if (buffer.updating || buffer.buffered.length === 0 || buffer.buffered.start(0) > edge - 10) continue;
      try {
        buffer.remove(0, edge);
        await once(buffer, 'updateend');
      } catch (error) {
        return;
      }
    }
  }

  // Put the film where it is to stand, once the pieces for that second have
  // come (a run begins at the picture before it that a film can be entered
  // at, which can lie seconds earlier).
  stand() {
    const ready = this.video.buffered;
    if (this.wanted === null || ready.length === 0) return;
    const last = ready.length - 1;
    let at = ready.start(last);
    if (this.exact) {
      at = Math.max(at, this.wanted + this.shift);
      if (at > ready.end(last) - 0.2 && !this.finished) return;          // not fetched yet
      at = Math.min(at, Math.max(ready.start(last), ready.end(last) - 0.2));
    }
    this.wanted = null;
    if (Math.abs(this.video.currentTime - at) > 0.05) {
      this.placing = true;
      this.video.currentTime = at;
    }
  }

  // The visitor moved in the film.
  sought() {
    if (this.placing) { this.placing = false; return; }
    const at = this.video.currentTime;
    const ready = this.until(at);
    if (ready > at + 0.1) return;                        // it is fetched
    const edge = this.edge();
    if (!this.finished && this.wanted === null && at >= edge - 0.5 && at <= edge + NEAR[this.choice.way]) return;
    this.jump(Math.max(0, at - this.shift));
  }

  // The end of what the run under way has fetched so far.
  edge() {
    const ready = this.video.buffered;
    return ready.length ? ready.end(ready.length - 1) : 0;
  }

  // Begin a new run of VLC at the film's second `at`; a jump that comes
  // while one is under way takes its place.
  async jump(at) {
    this.next = at;
    if (this.jumping) return;
    this.jumping = true;
    while (this.next !== null && !this.stopped) {
      const to = this.next;
      this.next = null;
      this.turn += 1;                                  // the run under way hands over nothing more
      if (this.cancel) this.cancel.abort();
      if (this.session) end(this.session);
      this.session = '';
      for (const buffer of Object.values(this.buffers)) {
        try {
          if (buffer.updating) await once(buffer, 'updateend');
          if (this.source.readyState === 'open') buffer.abort();
          buffer.remove(0, Infinity);
          await once(buffer, 'updateend');
        } catch (error) {
          this.fail('broken');
          this.jumping = false;
          return;
        }
      }
      if (this.next === null) this.run(to);
    }
    this.jumping = false;
  }

  // The room ended the run: go on behind what is fetched, and leave the
  // film standing where it stands.
  again() {
    const ready = this.video.buffered;
    const from = ready.length ? ready.end(ready.length - 1) : this.video.currentTime;
    this.run(Math.max(0, from - this.shift - 0.5), true);
  }

  // VLC has handed over the film's end: the room need not keep the run.
  async end(turn) {
    this.finished = true;
    if (turn === this.turn && this.session) {
      end(this.session);
      this.session = '';
    }
    for (const buffer of Object.values(this.buffers)) {
      if (buffer.updating) await once(buffer, 'updateend');
    }
    if (turn === this.turn && this.source.readyState === 'open') this.source.endOfStream();
  }

  fail(code, sentence = '') {
    if (this.stopped) return;
    this.hooks.failed(code, sentence);
  }

  stop() {
    this.stopped = true;
    this.turn += 1;
    if (this.cancel) this.cancel.abort();
    if (this.session) end(this.session);
    this.session = '';
    this.video.removeEventListener('seeking', this.onseeking);
    this.video.removeEventListener('error', this.onerror);
    this.video.removeEventListener('playing', this.onplaying);
    clearInterval(this.watch);
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
    if (this.address) URL.revokeObjectURL(this.address);
  }
}
