// rooms/world/www/engine/input.js — what the player's hands say: a direction
// to walk in and a few presses.
//
// Keyboard: the arrow keys or W A S D walk; Enter, Space or E is "act";
// Escape is "menu"; P is "phone". Touch and mouse: press anywhere on the
// world and drag, and a stick appears under the thumb; how far it is dragged
// is how fast the player walks. A short press without a drag is "act".
//
// While `frozen` is true (a window of the game is open) the direction is
// nothing and presses are not reported, so typing in a field never walks.
//
// A tap acts once. The browser makes a click of every tap as well, and by
// then the act may have opened a window whose button lies under the finger:
// that click would press it unasked. So the click that follows a tap which
// acted is swallowed before anything of the page hears it. Only that one:
// every other click begins with a press of its own, which ends the watch.

const STICK_RADIUS = 56;     // CSS pixels of drag for full speed
const DEAD_ZONE = 0.18;      // share of the radius that counts as no drag
const TAP_SECONDS = 0.25;
const WALK_KEYS = {
  ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0],
  KeyW: [0, -1], KeyS: [0, 1], KeyA: [-1, 0], KeyD: [1, 0],
};
const PRESS_KEYS = { Enter: 'act', Space: 'act', KeyE: 'act', Escape: 'menu', KeyP: 'phone' };

export class Input {
  // surface: the element that takes touches (the world's canvas);
  // press(name): called for 'act', 'menu' and 'phone'.
  constructor(surface, press) {
    this.frozen = false;
    this.held = new Set();
    this.stick = null;         // {id, startX, startY, x, y, since} while a pointer is down
    this.tapped = false;       // a tap has just acted: the click made of it is not a press
    this.press = press;
    window.addEventListener('pointerdown', () => { this.tapped = false; }, true);
    window.addEventListener('click', (event) => this.click(event), true);
    window.addEventListener('keydown', (event) => this.key(event, true));
    window.addEventListener('keyup', (event) => this.key(event, false));
    window.addEventListener('blur', () => this.letGo());
    document.addEventListener('visibilitychange', () => this.letGo());
    surface.addEventListener('pointerdown', (event) => this.down(surface, event));
    surface.addEventListener('pointermove', (event) => this.moved(event));
    surface.addEventListener('pointerup', (event) => this.up(event));
    surface.addEventListener('pointercancel', () => { this.stick = null; });
  }

  letGo() {
    this.held.clear();
    this.stick = null;
  }

  key(event, down) {
    const tag = event.target.tagName;
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(tag);
    if (event.code in WALK_KEYS) {
      // A key let go is let go wherever the keyboard is by then: a window
      // that opened in mid-walk may have given it to a field.
      if (!down) this.held.delete(event.code);
      if (typing) return;
      if (down) this.held.add(event.code);
      event.preventDefault();
    } else if (down && !event.repeat && event.code in PRESS_KEYS) {
      const name = PRESS_KEYS[event.code];
      // Escape always reaches the game (it closes windows). The others only
      // while nothing is being typed and no window is open, and not when a
      // button has the keyboard: Enter and Space are then that button's.
      if (name === 'menu' || !(typing || tag === 'BUTTON' || this.frozen)) {
        this.press(name);
        event.preventDefault();
      }
    }
  }

  down(surface, event) {
    if (this.frozen || this.stick) return;
    surface.setPointerCapture(event.pointerId);
    this.stick = { id: event.pointerId, startX: event.clientX, startY: event.clientY,
      x: 0, y: 0, since: performance.now(), dragged: false };
  }

  moved(event) {
    const stick = this.stick;
    if (!stick || stick.id !== event.pointerId) return;
    let x = (event.clientX - stick.startX) / STICK_RADIUS;
    let y = (event.clientY - stick.startY) / STICK_RADIUS;
    const length = Math.hypot(x, y);
    if (length > 1) { x /= length; y /= length; }
    if (length > DEAD_ZONE) stick.dragged = true;
    stick.x = length > DEAD_ZONE ? x : 0;
    stick.y = length > DEAD_ZONE ? y : 0;
  }

  up(event) {
    const stick = this.stick;
    if (!stick || stick.id !== event.pointerId) return;
    this.stick = null;
    if (!stick.dragged && (performance.now() - stick.since) / 1000 < TAP_SECONDS && !this.frozen) {
      this.tapped = true;
      this.press('act');
    }
  }

  click(event) {
    if (!this.tapped) return;
    this.tapped = false;
    event.stopPropagation();
    event.preventDefault();
  }

  // The direction to walk in: {x, y}, at most 1 long.
  direction() {
    if (this.frozen) return { x: 0, y: 0 };
    if (this.stick && (this.stick.x || this.stick.y)) return { x: this.stick.x, y: this.stick.y };
    let x = 0;
    let y = 0;
    for (const code of this.held) {
      x += WALK_KEYS[code][0];
      y += WALK_KEYS[code][1];
    }
    const length = Math.hypot(x, y);
    return length > 1 ? { x: x / length, y: y / length } : { x, y };
  }
}
