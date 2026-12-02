// rooms/world/www/phone/body.js — a body of the phone: one piece of it lying
// over the world, a frame of beams round a glass. The phone itself is one
// (the slab, with its home screen and its keys: phone.js), and an app may
// bring another that lies beside it (beside.js).
//
// A body knows where it lies, what it looks like and what a hand does with
// it: it is taken out and put away, dragged to where it is wanted, dragged
// over an edge to be rid of it, made wider or narrower by an end, and turned
// over. It knows nothing of what its glass shows: whoever makes it fills
// `glass`.
//
// What a body is like is its form's to say (forms/). A form is {
//   id       its name; the body carries the class wd-phone-<id>
//   side     the edge of the window a body of it comes out over
//   axis     'x' or 'y': the way the line through its two points runs. A
//            body turns over round that line (turn)
//   size(win, wish)   how large it is in the window `win` ({width,
//            height}): {width, height, free: {x, y} (the ways it can be
//            moved there: place.js), ends (CSS pixels at its left and its
//            right end by which the player makes it wider or narrower; 0
//            where its width is not the player's to choose)}. wish: {wide:
//            the share of the window's width the player chose, tall: the
//            height its glass is asked to have}; each is absent until
//            somebody wished
//   dock(win, size)   where it comes out when nobody has put it elsewhere
//   shape(size)       {frame: its beams (what polybar() answers; `outline`
//            is the body, `hole` the glass), glass: the glass's box, lies:
//            {name: CSS pixels}: where the glass lies in the body, told to
//            the style sheet as --wd-phone-<name>}
//   draw(ctx, shape)  draws it (what of the glass stays see-through shows
//            the glass's own background)
//   cover(win, size, at)   how much of the window it covers, from each
//            edge: {left, right, top, bottom}. What is laid out in the
//            window makes room by that much
//   stretch(win, size, at, end, by)   only where it has ends: its `end`
//            ('left' or 'right') was dragged `by` pixels to the right:
//            {wide: the share of the window's width it is to have, x: where
//            its left edge then lies}
// }

import { el } from '../ui/dom.js';
import { fromShares, gone, letGo, shares, showing } from './place.js';

const SHARP = 3;             // device pixels per CSS pixel at most
const DRAG = 5;              // CSS pixels a press on the body moves before it is a drag
const HOLD_SECONDS = 0.35;   // a press that rests this long is a hold
const TURN_SECONDS = 0.34;   // what turning over takes
const DEPTH = 700;           // CSS pixels from the eye to a body that turns over
const NONE = { left: 0, right: 0, top: 0, bottom: 0 };
// what a press must not begin on to take hold of the body: these are pressed, or scroll
const NOT_A_GRIP = 'button, a, input, select, textarea, label, .wd-phone-stage';

export class Body {
  // layer: where it lies; form: what it is like; label: what it is called;
  // store: {recall() -> {x, y, wide}, remember(values)}: where it lay, as
  // shares of its room, and how wide the player made it; page: the window.
  constructor(layer, form, { label, store, page = globalThis.window }) {
    Object.assign(this, { form, store, page });
    const kept = store.recall();
    this.kept = { x: kept.x, y: kept.y };      // where it rests, as shares of its room (place.js)
    this.wish = { wide: kept.wide };           // and `tall`, once what the glass shows has asked
    this.out = false;            // taken out, or away
    this.resting = false;        // a game has the window
    this.side = form.side;       // the edge it went away over
    this.held = null;            // a press on it: {id, x, y, from, end, moved, long, holding}
    this.most = null;            // the most it has covered of the window since it came to rest
    this.turning = Promise.resolve();
    this.heard = new Set();
    // What a short press on the body does, and a long one: {tap(), hold(held)},
    // set by whoever fills the glass. A press that moves is a drag instead.
    this.press = {};

    this.frame = el('canvas', { class: 'wd-phone-frame', 'aria-hidden': 'true' });
    this.glass = el('div', { class: 'wd-phone-glass' });
    this.grip = el('div', { class: 'wd-phone-grip' });
    this.ends = ['left', 'right'].map((end) => el('div', { class: `wd-phone-end wd-phone-end-${end}`, 'data-end': end, hidden: true }));
    // everything of it lies on one plate, which is what turns over
    this.plate = el('div', { class: 'wd-phone-turn' }, [this.grip, this.glass, this.frame, ...this.ends]);
    this.root = el('aside', { class: `wd-phone wd-phone-${form.id} wd-phone-away`, 'aria-label': label }, [this.plate]);
    this.root.inert = true;
    this.root.addEventListener('pointerdown', (event) => this.take(event));
    this.grip.addEventListener('pointermove', (event) => this.drag(event));
    this.grip.addEventListener('pointerup', (event) => this.drop(event, true));
    // the hold ends without a letting go when the browser takes it away, or
    // when the body is put aside in mid-drag (a game took the window)
    this.grip.addEventListener('lostpointercapture', (event) => this.drop(event, false));
    // A button pressed with the mouse or a finger lets go of the keyboard
    // again, or the next Enter meant for the world would press it once more.
    this.root.addEventListener('click', (event) => {
      const active = document.activeElement;
      if (event.detail > 0 && active && active.tagName === 'BUTTON' && this.root.contains(active)) active.blur();
    });
    layer.append(this.root);
    page.addEventListener('resize', () => {
      this.most = null;
      this.fit();
    });
    this.fit();
  }

  window() {
    return { width: this.page.innerWidth, height: this.page.innerHeight };
  }

  // heard(what) is called whenever it came, went or rests ('sight'), and
  // whenever it moved or changed its size ('lay'). Answers a function that
  // ends the listening.
  watch(heard) {
    this.heard.add(heard);
    return () => this.heard.delete(heard);
  }

  tell(what) {
    for (const heard of this.heard) heard(what);
  }

  // Whether it can be seen: out, and no game has the window.
  get seen() {
    return this.out && !this.resting;
  }

  // How much of the window it covers, from each edge (its form says);
  // nothing while it cannot be seen. While it rests in one place, that is
  // the most it has covered there: a glass that grows and shrinks with what
  // it shows must not have the world shift under it with every line.
  cover() {
    if (!this.seen) {
      this.most = null;
      return NONE;
    }
    const now = this.form.cover(this.window(), this.size, this.at);
    if (this.held && this.held.moved) {
      this.most = null;            // in the hand, it covers what it covers
      return now;
    }
    const most = this.most;
    this.most = most ? Object.fromEntries(Object.keys(now).map((edge) => [edge, Math.max(now[edge], most[edge])])) : now;
    return this.most;
  }

  takeOut() {
    if (this.resting || this.out) return;
    this.out = true;
    this.root.classList.remove('wd-phone-away');
    this.root.inert = false;
    this.fit();
    this.tell('sight');
  }

  // Put it away, over the edge `side`. What its glass shows stays as it is.
  away(side = this.form.side) {
    if (!this.out) return;
    this.out = false;
    this.side = side;
    const active = document.activeElement;
    if (active && this.root.contains(active)) active.blur();
    this.at = gone(this.window(), this.size, this.at, side);
    this.root.classList.add('wd-phone-away');
    this.root.inert = true;
    this.lay();
    this.tell('sight');
  }

  // A game has the window (true), or gave it back.
  rest(resting) {
    this.resting = resting;
    this.root.hidden = resting;
    this.tell('sight');
  }

  // What the glass shows needs it `tall` CSS pixels high. The form decides
  // what becomes of the wish; the body keeps its place (a body that rests
  // at the window's bottom grows upward).
  ask(tall) {
    if (this.wish.tall === tall) return;
    this.wish.tall = tall;
    this.fit();
  }

  // Lay the body out for the window as it is now.
  fit() {
    const win = this.window();
    this.size = this.form.size(win, this.wish);
    this.shape = this.form.shape(this.size);
    this.dock = this.form.dock(win, this.size);
    const { width, height, ends = 0 } = this.size;
    const { frame, root } = this;
    const ratio = Math.min(Math.max(this.page.devicePixelRatio || 1, 1), SHARP);
    frame.width = Math.round(width * ratio);
    frame.height = Math.round(height * ratio);
    const ctx = frame.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.form.draw(ctx, this.shape);
    const cut = (points) => `polygon(${points.map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(', ')})`;
    this.grip.style.clipPath = cut(this.shape.frame.outline);
    this.glass.style.clipPath = cut(this.shape.frame.hole);
    root.style.width = `${width}px`;
    root.style.height = `${height}px`;
    for (const [name, value] of Object.entries(this.shape.lies)) root.style.setProperty(`--wd-phone-${name}`, `${value.toFixed(1)}px`);
    root.style.setProperty('--wd-phone-ends', `${ends}px`);
    for (const end of this.ends) end.hidden = ends === 0;
    // a body in the hand stays in the hand
    if (!(this.held && this.held.moved && !this.held.end)) {
      const rest = fromShares(win, this.size, this.kept, this.dock);
      this.at = this.out ? rest : gone(win, this.size, rest, this.side);
    }
    this.lay();
  }

  // Put the body where `at` says.
  lay() {
    const { root, at } = this;
    root.style.transform = `translate(${Math.round(at.x)}px, ${Math.round(at.y)}px)`;
    const carried = this.held && this.held.moved && !this.held.end;
    root.style.opacity = carried ? String(showing(this.window(), this.size, at)) : '';
    this.tell('lay');
  }

  // Remember where it rests and how wide it is.
  remember() {
    this.store.remember({ ...this.kept, wide: this.wish.wide });
  }

  // A press on the body (not on what is pressed or scrolls inside it) takes
  // hold of it: by an end to change its width, anywhere else to move it.
  take(event) {
    if (this.held || event.button > 0 || event.target.closest(NOT_A_GRIP)) return;
    const end = event.target.closest('.wd-phone-end');
    const held = { id: event.pointerId, x: event.clientX, y: event.clientY, from: { ...this.at },
      size: this.size, end: end ? end.dataset.end : null, moved: false, long: null, holding: false };
    if (!held.end && this.press.hold) {
      held.long = setTimeout(() => {
        held.holding = true;
        this.press.hold(true);
      }, HOLD_SECONDS * 1000);
    }
    this.held = held;
    this.grip.setPointerCapture(event.pointerId);
  }

  // A press that was a hold is one no longer.
  unhold(held) {
    clearTimeout(held.long);
    if (held.holding) this.press.hold(false);
    held.holding = false;
  }

  drag(event) {
    const held = this.held;
    if (!held || held.id !== event.pointerId) return;
    const x = event.clientX - held.x;
    const y = event.clientY - held.y;
    if (!held.moved && Math.hypot(x, y) < DRAG) return;
    if (!held.moved) {
      held.moved = true;
      this.unhold(held);
      this.root.classList.add('wd-phone-held');
    }
    if (held.end) {
      // the other end stays where it is: the resting place follows the width
      const win = this.window();
      const made = this.form.stretch(win, held.size, held.from, held.end, x);
      this.wish.wide = made.wide;
      const size = this.form.size(win, this.wish);
      this.kept.x = shares(win, size, { x: made.x, y: this.at.y }).x;
      this.fit();
      return;
    }
    this.at = { x: held.from.x + x, y: held.from.y + y };
    this.lay();
  }

  // The body is let go (`kept`), or the hold was taken from the hand.
  drop(event, kept) {
    const held = this.held;
    if (!held || held.id !== event.pointerId) return;
    this.held = null;
    this.root.classList.remove('wd-phone-held');
    if (!held.moved) {
      const tapped = kept && !held.end && !held.holding;
      this.unhold(held);
      if (tapped && this.press.tap) this.press.tap();
      return;
    }
    if (held.end) {
      this.remember();
      return;
    }
    const win = this.window();
    const end = kept ? letGo(win, this.size, this.at, this.dock) : { away: null, at: held.from };
    if (end.away) {
      this.away(end.away);
      return;
    }
    this.at = end.at;
    if (kept) {
      // where it rests is kept along the ways it can be moved in this window
      const now = shares(win, this.size, this.at);
      const { free } = this.size;
      if (free.x) this.kept.x = now.x;
      if (free.y) this.kept.y = now.y;
      if (free.x || free.y) this.remember();
    }
    this.lay();
  }

  // Turn the body over round the line through its two points. At the moment
  // it is seen edge-on, swap() puts into the glass what its other side
  // shows. Answers a promise that is kept when it lies flat again. Where
  // nobody sees it, or the player asked for less motion, only the sides
  // change.
  turn(swap) {
    this.turning = this.turning.then(async () => {
      const calm = this.page.matchMedia && this.page.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (!this.seen || calm || !this.plate.animate || document.hidden) {
        swap();
        return;
      }
      const half = (from, to, easing) => {
        const at = (angle) => ({ transform: `perspective(${DEPTH}px) rotate${this.form.axis.toUpperCase()}(${angle}deg)` });
        const spin = this.plate.animate([at(from), at(to)], { duration: (TURN_SECONDS * 1000) / 2, easing });
        // a page that is hidden meanwhile draws no frame: the turn must not wait for one
        return Promise.race([spin.finished.catch(() => {}), new Promise((done) => { setTimeout(done, TURN_SECONDS * 1000); })]);
      };
      await half(0, 90, 'ease-in');
      swap();
      await half(-90, 0, 'ease-out');
    });
    return this.turning;
  }
}
