// rooms/world/www/phone/screens.js — the screens that are open on the phone,
// and which of them is in sight. Nothing here draws: whoever uses it says
// how a screen is opened and what is taken away when it is shut, so the
// whole coming and going can be played in a test.
//
// A screen is opened when the way back first leads to it, and stays open,
// as it was left, while it lies on the way back: under another screen, or
// with the phone put away. It is shut for good when it leaves the way back.
// One screen at most is in sight: the one that is on, while the phone's
// screen can be seen at all. A screen is told when it comes into sight
// (show) and when it leaves it (hide), and once when it is shut (close);
// it is never shut while it believes itself in sight.

export class Screens {
  // open(path): opens the screen at `path` and answers {made: what its app
  // answered to build(), …whatever else the phone keeps for it}; shut(path,
  // kept): takes away what open() made.
  constructor({ open, shut }) {
    Object.assign(this, { open, shut });
    this.live = new Map();       // path -> what open() answered
    this.seen = null;            // the path of the screen in sight, if any
  }

  // Follow the way back `way` (paths, home first; the last one is on).
  // `sight`: whether the phone's screen can be seen right now. Answers the
  // path that is on.
  follow(way, sight) {
    const on = way[way.length - 1];
    for (const path of [...this.live.keys()]) if (!way.includes(path)) this.close(path);
    if (!this.live.has(on)) this.live.set(on, this.open(on));
    const seen = sight ? on : null;
    if (seen !== this.seen) {
      this.tell(this.seen, 'hide');
      this.seen = seen;
      this.tell(seen, 'show');
    }
    return on;
  }

  tell(path, what) {
    const kept = this.live.get(path);
    if (kept && kept.made[what]) kept.made[what]();
  }

  close(path) {
    if (this.seen === path) {
      this.tell(path, 'hide');
      this.seen = null;
    }
    this.tell(path, 'close');
    this.shut(path, this.live.get(path));
    this.live.delete(path);
  }
}
