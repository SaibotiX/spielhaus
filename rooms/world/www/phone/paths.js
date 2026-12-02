// rooms/world/www/phone/paths.js — where on the phone one is: which screen is
// on, and the way back from it. Nothing here draws or knows an app, so it is
// the same in a test.
//
// A screen is known by its path. '' is the home screen; 'settings' is an
// app's first screen, by the app's name; 'settings/ai' is a screen further
// in. The phone shows a path the way a shell would write it: ~ for home,
// then ~/settings, ~/settings/ai.
//
// The way back is a stack of paths, home at its bottom and the screen that is
// on at its top. A screen leads on to another (go): that one is put on top,
// unless it already lies on the way back, in which case the way is walked
// back to it; so no screen is ever open twice. From outside the phone (a key
// of the page, a button of the world) one lands on a screen directly (open):
// the way back then leads up through the screens above it, as if one had
// come that way.

export const HOME = '';

// 'settings/ai' -> {app: 'settings', screen: 'ai'}; an app's first screen is ''.
export function parts(path) {
  const cut = path.indexOf('/');
  return cut < 0 ? { app: path, screen: '' } : { app: path.slice(0, cut), screen: path.slice(cut + 1) };
}

// The paths from home down to `path`: 'settings/ai' -> ['', 'settings',
// 'settings/ai'].
export function trail(path) {
  if (path === HOME) return [HOME];
  const names = path.split('/');
  return [HOME, ...names.map((_, index) => names.slice(0, index + 1).join('/'))];
}

export class Paths {
  // known(path): is there a screen at this path?
  constructor(known) {
    this.known = known;
    this.way = [HOME];
  }

  // The path of the screen that is on.
  get at() {
    return this.way[this.way.length - 1];
  }

  // The way back, home first.
  get stack() {
    return [...this.way];
  }

  // From a screen: go on to `path`. Answers whether there is such a screen.
  go(path) {
    if (!this.known(path)) return false;
    const place = this.way.indexOf(path);
    if (place >= 0) this.way.length = place + 1;
    else this.way.push(path);
    return true;
  }

  // From outside the phone: stand at `path`, with the screens above it on the
  // way back. Answers whether there is such a screen.
  open(path) {
    if (!this.known(path)) return false;
    this.way = trail(path).filter((step) => step === HOME || this.known(step));
    return true;
  }

  // One screen back. Answers false at home, where there is nothing to go
  // back to.
  back() {
    if (this.way.length === 1) return false;
    this.way.pop();
    return true;
  }
}
