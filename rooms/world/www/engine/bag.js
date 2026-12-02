// rooms/world/www/engine/bag.js — what the player carries from one feature of
// a place to another: what was harvested on the way to where it is fed. A
// kind of thing is known by a name (a crop's), with the word it is shown by
// and how many of it fit; whoever puts something in says both. The phone's
// Bag app lists what is in it (apps/bag).
//
// The bag keeps everything in the object it is handed, which the page
// remembers between visits (engine/features.js).

export class Bag {
  // state: {kind: {count, word}}, as it was remembered (or {})
  constructor(state) {
    this.state = state && typeof state === 'object' ? state : {};
    this.watchers = new Set();
  }

  count(kind) {
    return this.state[kind] ? this.state[kind].count : 0;
  }

  // How many more things of `kind` can be carried, when `room` of them can
  // be carried at all.
  free(kind, room = Infinity) {
    return Math.max(0, room - this.count(kind));
  }

  // Put `count` things of `kind` in, as far as `room` allows. Answers how
  // many went in.
  add(kind, count, { word = kind, room = Infinity } = {}) {
    const added = Math.max(0, Math.min(count, this.free(kind, room)));
    if (added > 0) {
      this.state[kind] = { count: this.count(kind) + added, word };
      this.tell();
    }
    return added;
  }

  // Take up to `count` things of `kind` out. Answers how many there were.
  take(kind, count) {
    const taken = Math.max(0, Math.min(count, this.count(kind)));
    if (taken > 0) this.state[kind].count -= taken;
    if (this.count(kind) === 0) delete this.state[kind];
    if (taken > 0) this.tell();
    return taken;
  }

  // What is carried: [{kind, word, count}], in the order it came into the
  // bag; nothing for empty hands.
  things() {
    return Object.entries(this.state).map(([kind, thing]) => ({ kind, word: thing.word, count: thing.count }));
  }

  // changed() is called whenever something went in or came out. Answers a
  // function that ends the listening.
  watch(changed) {
    this.watchers.add(changed);
    return () => this.watchers.delete(changed);
  }

  tell() {
    for (const changed of this.watchers) changed();
  }
}
