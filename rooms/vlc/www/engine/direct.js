// rooms/vlc/www/engine/direct.js — plays a file as it lies in the library:
// the browser fetches it from the room in parts and does the rest itself.
// Nothing is converted, and a jump in the film costs nothing.
//
// A browser does not always say what it cannot play. A film whose picture
// it does not know it plays as sound alone, and one whose sound it does not
// know it plays silently. Both are watched for here and told to whoever
// started the playing (`failed`), so that the film can go through VLC
// instead.

import { fileAddress } from './api.js';

const HEARD = 2.5;           // seconds a film has run before it is asked whether it sounds

// Whether the element plays sound for what it holds: true, false, or null
// where the browser does not tell (each tells in its own way, if at all).
function sounds(video) {
  if (typeof video.mozHasAudio === 'boolean') return video.mozHasAudio;
  if (typeof video.webkitAudioDecodedByteCount === 'number') return video.webkitAudioDecodedByteCount > 0;
  return null;
}

export class Direct {
  // video: the element; info: what the room says about the file; hooks:
  // {failed(code): it does not play this way, proved(): it does}.
  constructor(video, info, hooks) {
    Object.assign(this, { video, info, hooks, shift: 0, exact: true, over: false, asked: false, ran: 0, last: 0 });
    this.listeners = {
      loadedmetadata: () => this.known(),
      error: () => this.fail('unplayable'),
      playing: () => this.looked(),
      timeupdate: () => this.heard(),
    };
  }

  start(at) {
    this.at = at;
    for (const [name, listener] of Object.entries(this.listeners)) this.video.addEventListener(name, listener);
    this.video.src = fileAddress(this.info.id);
  }

  // The element knows the film now: go to where it is to begin.
  known() {
    if (this.at > 0 && Number.isFinite(this.video.duration)) {
      this.video.currentTime = Math.min(this.at, Math.max(0, this.video.duration - 1));
    }
    this.at = 0;
  }

  // Running, a film has a picture if the browser knows its kind at all.
  looked() {
    const picture = this.info.facts ? Boolean(this.info.facts.picture) : this.info.kind === 'video';
    if (picture && this.info.facts && !(this.video.videoWidth > 0)) this.fail('no_picture');
    this.last = this.video.currentTime;
  }

  heard() {
    const now = this.video.currentTime;
    if (now > this.last && now - this.last < 1) this.ran += now - this.last;
    this.last = now;
    if (this.asked || this.ran < HEARD) return;
    this.asked = true;
    const sound = this.info.facts && this.info.facts.sound && this.info.facts.sound.length > 0;
    if (sound && sounds(this.video) === false) this.fail('no_sound');
    else this.hooks.proved();
  }

  fail(code) {
    if (this.over) return;
    this.hooks.failed(code);
  }

  jump() {
    // the browser fetches the part it needs by itself
  }

  stop() {
    this.over = true;
    for (const [name, listener] of Object.entries(this.listeners)) this.video.removeEventListener(name, listener);
    this.video.pause();
    this.video.removeAttribute('src');
    this.video.load();
  }
}
