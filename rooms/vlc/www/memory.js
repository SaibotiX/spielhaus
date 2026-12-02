// rooms/vlc/www/memory.js — what this browser remembers of how the room was
// used: how loud it was, the size of the subtitles, the equalizer, which
// subtitle and sound track were chosen for a film. Kept in the browser, for
// each device by itself (a phone wants other things than a television);
// where a film was left is not here: the room's server keeps that, so that
// it is known on every device (api.js, places).

const PREFIX = 'vlc.';
const CHOICES = 'choices';
const CHOICES_MOST = 300;

// What is remembered under `name`, or `otherwise`.
export function recall(name, otherwise) {
  try {
    const kept = localStorage.getItem(PREFIX + name);
    return kept === null ? otherwise : JSON.parse(kept);
  } catch (error) {
    return otherwise;
  }
}

export function keep(name, value) {
  try {
    localStorage.setItem(PREFIX + name, JSON.stringify(value));
  } catch (error) {
    // a browser that keeps nothing begins anew every time
  }
}

// What was chosen for the file `id` ({subtitle, drawn, audio}), or {}.
export function chosen(id) {
  const all = recall(CHOICES, {});
  return all && typeof all === 'object' && all[id] && typeof all[id] === 'object' ? all[id] : {};
}

// Remember a choice for the file `id`; the oldest are forgotten.
export function choose(id, changes) {
  const all = recall(CHOICES, {});
  const entry = { ...(all[id] || {}), ...changes };
  delete all[id];
  all[id] = entry;
  const ids = Object.keys(all);
  for (const old of ids.slice(0, Math.max(0, ids.length - CHOICES_MOST))) delete all[old];
  keep(CHOICES, all);
}
