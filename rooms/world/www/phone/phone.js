// rooms/world/www/phone/phone.js — the phone the player carries: a device
// that lies over the world, with a home screen of apps and, in every app,
// the screens that app brings. The world stays in sight beside it and goes
// on while it is out; the player walks with it in hand.
//
// The phone is a frame and nothing else. Its own body is a slab
// (forms/slab.js; body.js says what a body does): in it, the phone knows
// which screen is on and the way back (paths.js) and how a screen comes and
// goes (screens.js). Beside it lie the bodies that apps bring for what goes
// on by itself (beside.js). It knows no app: an app is handed to it
// (main.js), and what an app shows is written where it always was (the
// radio's in radio/, a game's in games/) or, where the app is the thing
// itself, in the app's own folder (apps/). So a thing of the room is written
// once and shown wherever it is wanted: a change to it is made in one place.
//
// An app is {
//   id       its name in a path, lower case: the app 'settings' is ~/settings
//   name     what stands under its sign, and over its first screen
//   sign     sign(ctx, {x, y, size}): draws its sign into that square
//   screens  {'': screen, 'ai': screen, …}: its screens by the rest of their
//            path; '' is the one a press on its sign opens
//   settings (optional) what it adds to the Settings' pages (apps/settings)
//   beside   (optional) what it shows beside the phone, in a body of its
//            own: {form, label, build(view)} (beside.js)
// }
// A screen is {title?, build(view)}. build() fills view.body, the part of
// the phone's screen that is the app's, once, when the screen is first
// opened. view is {body, go(path): lead on to another screen of the phone,
// beside: what the app shows beside the phone (beside.js: out, takeOut(),
// away(), toggle(), watch(heard)), or null}.
// build() may answer whichever of these it needs:
//   show()   the screen came into sight (also the first time): look at how
//            things stand now, and begin whatever only a screen in sight needs
//   hide()   it left sight: another screen lies over it, the phone was put
//            away, or a window of the game lies over the phone
//   close()  it was closed for good: let go of what the page holds for it
// A screen stays open, as it was left, while it lies on the way back and
// while the phone is away; so an app that plays or reads something goes on
// where it was. What must outlive the visit the app keeps itself (memory.js).

import { memory } from '../memory.js';
import { LINE } from '../shapes/colors.js';
import { drawCube } from '../shapes/cube.js';
import { clear, el } from '../ui/dom.js';
import { picture } from '../ui/picture.js';
import { Beside } from './beside.js';
import { Body } from './body.js';
import { drawSign, slab } from './forms/slab.js';
import { homeScreen } from './home.js';
import { HOME, Paths, parts, trail } from './paths.js';
import { Screens } from './screens.js';

const NO_SCREEN = 'This screen could not be opened. Go back and try again.';
const EDGES = ['left', 'right', 'top', 'bottom'];

// The phone's own style sheet, fetched with the phone.
document.head.append(el('link', { rel: 'stylesheet', href: new URL('./phone.css', import.meta.url).href }));

// The three keys under the screen, each a small drawing.
const KEYS = {
  back(ctx) {
    ctx.beginPath();
    ctx.moveTo(15, 5);
    ctx.lineTo(8, 12);
    ctx.lineTo(15, 19);
    ctx.stroke();
  },
  home(ctx) {
    drawCube(ctx, { cx: 12, cy: 12, a: 8.5, b: 4.6, colors: ['#fff6c9', '#ffd966', '#f2a93b'], line: LINE, lineWidth: 1.8 });
  },
  away(ctx) {
    ctx.beginPath();
    ctx.moveTo(6, 6);
    ctx.lineTo(18, 18);
    ctx.moveTo(18, 6);
    ctx.lineTo(6, 18);
    ctx.stroke();
  },
};

function key(name, label, press) {
  return el('button', { class: 'wd-phone-key', type: 'button', 'aria-label': label, onclick: press }, [
    picture(24, 24, (ctx) => {
      Object.assign(ctx, { strokeStyle: LINE, lineWidth: 3, lineCap: 'round', lineJoin: 'round' });
      KEYS[name](ctx);
    }),
  ]);
}

export class Phone {
  // layer: where it lies; apps: the apps on it, in the order of the home
  // screen; store: {recall, remember}: where its bodies lay; page: the window.
  constructor(layer, apps, { store = memory('world.phone'), page = globalThis.window } = {}) {
    this.apps = new Map(apps.map((app) => [app.id, app]));
    this.first = homeScreen(apps);
    this.paths = new Paths((path) => this.screen(path) !== null);
    // the screens that are open: each keeps its part of the stage (node)
    this.screens = new Screens({ open: (path) => this.make(path), shut: (path, kept) => kept.node.remove() });
    this.deep = 1;               // how long the way back was at the last look
    this.shaded = false;         // a window of the game lies over the phone
    this.heard = new Set();
    // One entry of the browser's memory holds where every body lay: the
    // phone's own at its top, those beside it by their app's name.
    const kept = store.recall();
    const places = { own: { x: kept.x, y: kept.y }, beside: kept.beside && typeof kept.beside === 'object' ? kept.beside : {} };
    const keep = () => store.remember({ ...places.own, beside: places.beside });

    this.body = new Body(layer, slab, { label: 'Your phone', page,
      store: { recall: () => places.own, remember: (values) => { places.own = { x: values.x, y: values.y }; keep(); } } });
    this.crumbs = el('nav', { class: 'wd-phone-strip', 'aria-label': 'Where on the phone you are' });
    this.stage = el('div', { class: 'wd-phone-stage' });
    this.keys = {
      back: key('back', 'Back', () => this.back()),
      home: key('home', 'Home screen', () => this.go(HOME)),
      away: key('away', 'Put the phone away', () => this.away()),
    };
    this.body.glass.append(this.crumbs, this.stage,
      el('nav', { class: 'wd-phone-keys', 'aria-label': 'The phone\'s keys' }, Object.values(this.keys)));
    this.body.watch((what) => {
      if (what === 'sight') this.look();
      this.tell();
    });

    // what apps show beside the phone, each in a body of its own
    this.beside = new Map();
    for (const app of apps) {
      if (!app.beside) continue;
      const beside = new Beside(layer, app, { page,
        store: { recall: () => places.beside[app.id] || {}, remember: (values) => { places.beside[app.id] = values; keep(); } } });
      beside.watch(() => this.tell());
      this.beside.set(app.id, beside);
    }
    this.look();
    for (const beside of this.beside.values()) beside.restore();
  }

  // The screen at `path`: {title, build}, or null when there is none.
  screen(path) {
    if (path === HOME) return this.first;
    const { app, screen } = parts(path);
    const found = this.apps.get(app);
    const made = found && Object.hasOwn(found.screens, screen) ? found.screens[screen] : null;
    return made ? { title: made.title || found.name, build: made.build } : null;
  }

  // Whether the phone itself is out (what lies beside it is asked for itself).
  get out() {
    return this.body.out;
  }

  // heard() is called whenever a body of the phone came, went, moved or
  // changed its size. Answers a function that ends the listening.
  watch(heard) {
    this.heard.add(heard);
    return () => this.heard.delete(heard);
  }

  // How much of the window the phone and what lies beside it cover now,
  // from each edge: {left, right, top, bottom} in CSS pixels (each body's
  // form says: forms/).
  cover() {
    const covers = [this.body, ...this.beside.values()].map((one) => one.cover());
    return Object.fromEntries(EDGES.map((edge) => [edge, Math.max(...covers.map((cover) => cover[edge]))]));
  }

  // Its sign, for a button of the page: draws into the box {width, height}.
  sign(ctx, box) {
    drawSign(ctx, box);
  }

  // Take it out, at the screen `path` when one is named (from outside the
  // phone: paths.js), else where it was.
  takeOut(path = null) {
    if (this.body.resting || (path !== null && !this.paths.open(path))) return;
    this.body.takeOut();
    this.look();
  }

  // Put it away. Its screens stay as they are.
  away() {
    this.body.away();
  }

  toggle() {
    if (this.body.out) this.away();
    else this.takeOut();
  }

  // The key that leads out of everything (Escape): a screen back, from the
  // home screen away; and a phone that is away comes out.
  escape() {
    if (!this.body.out) this.takeOut();
    else if (!this.back()) this.away();
  }

  // A game has the window (true), or gave it back: every body steps aside.
  rest(resting) {
    this.body.rest(resting);
    for (const beside of this.beside.values()) beside.rest(resting);
  }

  // A window of the game lies over the phone (true), or was closed: what
  // the bodies show is out of sight meanwhile.
  shade(shaded) {
    this.shaded = shaded;
    for (const beside of this.beside.values()) beside.shade(shaded);
    this.look();
  }

  go(path) {
    if (this.paths.go(path)) this.look();
  }

  // One screen back; answers false at the home screen.
  back() {
    const went = this.paths.back();
    if (went) this.look();
    return went;
  }

  tell() {
    for (const heard of this.heard) heard();
  }

  // Open the screen at `path`: its part of the stage, filled by its app.
  make(path) {
    const { title, build } = this.screen(path);
    const body = el('div', { class: 'wd-phone-body' });
    const node = el('section', { class: 'wd-phone-view', 'aria-label': title || 'Home screen' }, [
      title && el('h2', { class: 'wd-phone-title', text: title }), body]);
    this.stage.append(node);
    let made = null;
    try {
      made = build({ body, go: (to) => this.go(to), beside: this.beside.get(parts(path).app) || null });
    } catch (error) {
      clear(body);
      body.append(el('p', { class: 'wd-error', role: 'alert', text: NO_SCREEN }));
      queueMicrotask(() => { throw error; });     // said on the screen, and not swallowed
    }
    return { node, made: made || {} };
  }

  // Make what is shown follow the way back and whether the phone is in sight.
  look() {
    const way = this.paths.stack;
    const on = this.screens.follow(way, this.body.seen && !this.shaded);
    for (const [path, { node }] of this.screens.live) {
      const now = path === on;
      if (now && !node.classList.contains('wd-phone-on')) {
        // a screen further in comes from the right, one on the way back from the left
        node.classList.remove('wd-phone-in', 'wd-phone-back');
        node.classList.add(way.length >= this.deep ? 'wd-phone-in' : 'wd-phone-back');
      }
      node.classList.toggle('wd-phone-on', now);
    }
    this.deep = way.length;
    this.strip(on);
    this.keys.back.disabled = way.length === 1;
    this.keys.home.disabled = on === HOME;
  }

  // The strip over the screen: the path of the screen that is on, each step
  // of it a way back there.
  strip(on) {
    clear(this.crumbs);
    const steps = trail(on).filter((path) => this.screen(path) !== null);
    steps.forEach((path, index) => {
      const name = path === HOME ? '~' : path.slice(path.lastIndexOf('/') + 1);
      if (index > 0) this.crumbs.append(el('span', { class: 'wd-phone-crumb-gap', 'aria-hidden': 'true', text: '/' }));
      this.crumbs.append(index === steps.length - 1
        ? el('span', { class: 'wd-phone-crumb wd-phone-crumb-on', 'aria-current': 'page', text: name })
        : el('button', { class: 'wd-phone-crumb', type: 'button', text: name, onclick: () => this.go(path) }));
    });
  }
}
