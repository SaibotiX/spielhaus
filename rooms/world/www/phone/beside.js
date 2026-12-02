// rooms/world/www/phone/beside.js — what an app shows beside the phone: one
// view in a body of its own (body.js), of whatever form the app names
// (forms/). The phone's own body shows one screen at a time and is put away
// between two looks. A body beside it is another matter: it lies where the
// player put it and goes on by itself, whatever the phone shows and whether
// the phone is out at all (a feed of cards under a film). It is taken out
// and put away for itself, and where it lay, how wide it was and whether it
// was out are found again at the next visit.
//
// An app brings it as `beside`: {form, label, build(view)}. build() fills
// view.body once, when the body is first taken out. view is {body, ask(tall):
// ask for a glass that many CSS pixels high, turn(swap): turn the body over
// (body.js), away(): put it away}. build() may answer what a screen of the
// phone may (show, hide, close: phone.js says when each is called) and, for
// a press on the body that is no drag, tap() (a short one) and hold(held) (a
// long one, while it lasts).

import { el } from '../ui/dom.js';
import { Body } from './body.js';

const NO_VIEW = 'This could not be shown. Put it away and take it out again.';

export class Beside {
  // layer: where it lies; app: the app that brings it; store: {recall() ->
  // {x, y, wide, out}, remember(values)}; page: the window.
  constructor(layer, app, { store, page = globalThis.window }) {
    const { form, label, build } = app.beside;
    this.build = build;
    this.store = store;
    this.kept = store.recall();
    this.made = null;            // what build() answered, once it was called
    this.shaded = false;         // a window of the game lies over it
    this.sight = false;          // whether its view believes itself in sight
    this.body = new Body(layer, form, { label: label || app.name, page,
      store: { recall: () => this.kept, remember: (values) => this.remember(values) } });
    this.body.watch((what) => { if (what === 'sight') this.look(); });
  }

  remember(values = this.kept) {
    this.kept = { x: values.x, y: values.y, wide: values.wide, out: this.body.out };
    this.store.remember(this.kept);
  }

  get out() {
    return this.body.out;
  }

  // heard(what) as a body tells it (body.js). Answers a function that ends
  // the listening.
  watch(heard) {
    return this.body.watch(heard);
  }

  cover() {
    return this.body.cover();
  }

  // Take it out as it was at the last visit, if it was out then.
  restore() {
    if (this.kept.out === true) this.takeOut();
  }

  takeOut() {
    if (this.body.resting || this.body.out) return;
    if (!this.made) this.fill();
    this.body.takeOut();
  }

  away() {
    if (!this.body.out) return;
    this.body.away();
  }

  toggle() {
    if (this.body.out) this.away();
    else this.takeOut();
  }

  rest(resting) {
    this.body.rest(resting);
  }

  // A window of the game lies over it (true), or was closed.
  shade(shaded) {
    this.shaded = shaded;
    this.look();
  }

  // Fill the glass: the app builds its view into it.
  fill() {
    const { body } = this;
    const node = el('div', { class: 'wd-phone-body' });
    body.glass.append(node);
    try {
      this.made = this.build({ body: node, ask: (tall) => body.ask(tall), turn: (swap) => body.turn(swap),
        away: () => this.away() }) || {};
    } catch (error) {
      this.made = {};
      node.replaceChildren(el('p', { class: 'wd-error', role: 'alert', text: NO_VIEW }));
      queueMicrotask(() => { throw error; });     // said on the glass, and not swallowed
    }
    body.press = { tap: this.made.tap, hold: this.made.hold };
  }

  // Tell the view when it comes into sight and when it leaves it, and keep
  // in mind whether the body is out (it went away over an edge, too).
  look() {
    const sight = this.body.seen && !this.shaded;
    if (this.made && sight !== this.sight) {
      this.sight = sight;
      const told = this.made[sight ? 'show' : 'hide'];
      if (told) told();
    }
    if (this.kept.out !== this.body.out) this.remember();
  }
}
