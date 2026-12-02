// rooms/vlc/www/engine/abilities.js — what this browser can play, asked of
// the browser itself, and so which way a film is played.
//
// There are three ways (engine/player.js tries them in this order):
//   direct   the file as it lies in the library: nothing is converted, and
//            a jump in the film costs nothing. Possible when the browser
//            knows the file's wrapping, its picture and its sound.
//   copy     VLC passes the picture on as the film holds it and makes the
//            sound AAC: for a film whose sound the browser does not know
//            (cinema sound), or whose wrapping it does not open.
//   convert  VLC makes the picture H.264 as well: everything else.
// A browser's word is not always true (it may say "maybe" and then show no
// picture), so what really happened with a kind of file is remembered in
// this browser and believed before the browser's word the next time.

const SOUND = { aac: 'mp4a.40.2', mp3: 'mp3', opus: 'opus', vorbis: 'vorbis', flac: 'flac',
  ac3: 'ac-3', eac3: 'ec-3', alac: 'alac' };
const PICTURE = { vp9: 'vp9', vp8: 'vp8', theora: 'theora' };
const KEPT = 'vlc.ways';     // what was learnt: {signature: {direct: false, copy: false}}
const KEPT_MOST = 200;

// The class a film from VLC is handed to: the browser's Media Source, or
// in some mobile browsers its managed kind; null where there is neither.
export function sourceClass() {
  if (typeof MediaSource !== 'undefined') return MediaSource;
  if (typeof ManagedMediaSource !== 'undefined') return ManagedMediaSource;
  return null;
}

// What kind of file this is, in one word that a verdict is kept under.
function signature(info) {
  const facts = info.facts || {};
  const picture = facts.picture ? (facts.picture.name || facts.picture.family) : '-';
  const sound = facts.sound && facts.sound[0] ? facts.sound[0].family : '-';
  return `${info.type || '?'}|${picture}|${sound}`;
}

function learnt() {
  try {
    const kept = JSON.parse(localStorage.getItem(KEPT) || '{}');
    return kept && typeof kept === 'object' ? kept : {};
  } catch (error) {
    return {};
  }
}

// Note that `way` did or did not work for this kind of file; alone: for
// this one file and no other of its kind (VLC loses pictures of one film
// and of none like it).
export function remember(info, way, worked, alone = false) {
  const kept = learnt();
  const name = alone ? `file:${info.id}` : signature(info);
  const entry = { ...(kept[name] || {}), [way]: worked };
  delete kept[name];
  kept[name] = entry;                               // the newest last
  const names = Object.keys(kept);
  for (const old of names.slice(0, Math.max(0, names.length - KEPT_MOST))) delete kept[old];
  try {
    localStorage.setItem(KEPT, JSON.stringify(kept));
  } catch (error) {
    // a browser that keeps nothing asks its own word every time
  }
}

function known(info, way) {
  const kept = learnt();
  for (const name of [`file:${info.id}`, signature(info)]) {
    const entry = kept[name];
    if (entry && typeof entry[way] === 'boolean') return entry[way];
  }
  return null;
}

// The name a browser is asked with for the film's picture and sound.
function pictureName(facts) {
  return facts.picture ? (facts.picture.name || PICTURE[facts.picture.family] || '') : '';
}

function soundName(facts, track) {
  const sound = facts.sound && facts.sound[track || 0];
  return sound ? (SOUND[sound.family] || '') : '';
}

// Whether the browser plays the file as it is. `audio`: the sound track
// that is wanted (a browser plays a film's first one and no other).
export function direct(info, video, audio = null) {
  const facts = info.facts;
  if (!info.type) return false;                     // a wrapping no browser opens
  if (!facts) return true;                          // VLC is not there: all there is to try
  if (audio !== null && audio !== 0) return false;
  const verdict = known(info, 'direct');
  if (verdict !== null) return verdict;
  const names = [];
  if (facts.picture) {
    if (!pictureName(facts)) return false;
    names.push(pictureName(facts));
  }
  if (facts.sound && facts.sound.length) {
    if (facts.sound[0].family === 'pcm' && info.type === 'audio/wav') return video.canPlayType('audio/wav') !== '';
    if (!soundName(facts, 0)) return false;
    names.push(soundName(facts, 0));
  }
  // a MOV file (video/quicktime) is an MP4 file to a browser
  const type = info.type === 'video/quicktime' ? 'video/mp4' : info.type;
  const plain = type === 'audio/mpeg' || type === 'audio/flac' || type === 'audio/aac';
  return video.canPlayType(plain ? type : `${type}; codecs="${names.join(', ')}"`) !== '';
}

// Whether the browser takes the film's own picture from VLC.
export function copy(info) {
  const facts = info.facts;
  const Source = sourceClass();
  if (!facts || !facts.picture || !facts.picture.name || Source === null) return false;
  const verdict = known(info, 'copy');
  if (verdict !== null) return verdict;
  return Source.isTypeSupported(`video/mp4; codecs="${facts.picture.name}"`);
}

// The kinds of sound this browser plays as they lie in a film. The room
// hands such a sound on untouched where VLC cannot bring it whole (a run in
// which VLC draws a subtitle into a film with Opus sound).
export function takes() {
  const Source = sourceClass();
  return Source !== null && Source.isTypeSupported('audio/mp4; codecs="opus"') ? ['opus'] : [];
}

// Whether anything from VLC can be played here at all.
export function fromVlc(info) {
  return Boolean(info.facts) && sourceClass() !== null;
}

// The ways to try for a file, the best first. wanted: 'auto', or one way
// alone ('direct', 'copy', 'convert'); drawn: a subtitle VLC is to draw,
// which only a converted picture can carry.
export function ways(info, video, { wanted = 'auto', audio = null, drawn = null } = {}) {
  const picture = Boolean(info.facts && info.facts.picture);
  const found = [];
  if (!drawn && direct(info, video, audio)) found.push('direct');
  if (fromVlc(info)) {
    if (!picture) found.push('sound');
    else {
      if (!drawn && copy(info)) found.push('copy');
      found.push('convert');
    }
  }
  if (wanted === 'auto') return found;
  if (wanted === 'direct') return info.type ? ['direct'] : [];
  if (!picture) return found.filter((way) => way === 'sound');
  return found.includes(wanted) ? [wanted] : found.filter((way) => way === 'convert');
}
