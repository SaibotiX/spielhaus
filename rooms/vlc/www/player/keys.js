// rooms/vlc/www/player/keys.js — the keyboard, with VLC's own keys where a
// browser leaves them free: Space plays and pauses, F is the full screen, M
// mutes, N and P go to the next file and the one before, V and B go through
// the subtitles and the sound tracks, G and H move the subtitles, [ and ]
// slow down and speed up, E shows the next picture, S stops.
//
// It turns a key into what it asks for (`ask(name, value)`, the stage's
// own words) and nothing else. A key that is typed into a field of the
// page (the search, a slider that has the keys) is left to that field.

// key -> [what it asks for, its value]; "Shift+" and the like stand before
// the key they go with
const KEYS = {
  ' ': ['toggle'], k: ['toggle'], f: ['full'], m: ['mute'], n: ['next'], p: ['previous'], s: ['stop'],
  ArrowLeft: ['skip', -10], ArrowRight: ['skip', 10], 'Shift+ArrowLeft': ['skip', -3], 'Shift+ArrowRight': ['skip', 3],
  'Alt+ArrowLeft': ['skip', -10], 'Alt+ArrowRight': ['skip', 10],
  'Control+ArrowLeft': ['skip', -60], 'Control+ArrowRight': ['skip', 60],
  ArrowUp: ['louder', 0.05], ArrowDown: ['louder', -0.05],
  ']': ['faster', 1], '[': ['faster', -1], '+': ['faster', 1], '-': ['faster', -1], '=': ['speed', 1],
  v: ['subtitle'], b: ['track'], g: ['words', -1], h: ['words', 1],
  e: ['picture'], a: ['shape'], c: ['crop'], z: ['zoom'], l: ['loop'], r: ['mix'], t: ['show'], i: ['show'],
  'Shift+S': ['snapshot'], Escape: ['back'],
};

// Listen on `target` and call ask(name, value) for the keys of the list
// while live() says the player is there. Answers a function that stops it.
export function listen(target, ask, live) {
  const pressed = (event) => {
    if (!live() || event.metaKey) return;
    const where = event.target;
    const typing = where && (where.tagName === 'INPUT' || where.tagName === 'SELECT' || where.tagName === 'TEXTAREA')
      && !(where.type === 'range' && event.key.length === 1);
    if (typing && event.key !== 'Escape') return;
    const held = `${event.ctrlKey ? 'Control+' : ''}${event.altKey ? 'Alt+' : ''}${event.shiftKey ? 'Shift+' : ''}`;
    const plain = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    // a key with what is held beside it first ("Shift+S"); a sign that needs
    // Shift to be typed at all ("+") counts as itself
    const found = KEYS[held + (event.key.length === 1 && event.shiftKey ? event.key.toUpperCase() : plain)]
      || (!event.ctrlKey && !event.altKey ? KEYS[plain] : undefined);
    if (!found) return;
    event.preventDefault();
    ask(found[0], found[1]);
  };
  target.addEventListener('keydown', pressed);
  return () => target.removeEventListener('keydown', pressed);
}
