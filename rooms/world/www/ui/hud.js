// rooms/world/www/ui/hud.js — what lies over the world while the player
// walks: a button for each thing the player carries and can take out (the
// phone), the name of the place just entered, a button for what can be done
// here, a line for news, the stick under a thumb, and the dark that a door
// fades through.

import { el } from './dom.js';
import { picture } from './picture.js';

const TITLE_SECONDS = 2.6;
const NOTICE_SECONDS = 6;
const FADE_SECONDS = 0.16;
const PROMPT_REACH = 76;     // CSS pixels from the window's bottom to the top of the button for what can be done
const TOOL = { width: 34, height: 46 };      // a tool's sign on its button, in CSS pixels

export class Hud {
  // act(): what the button for the thing at hand does; tools: [{label,
  // sign(ctx, {width, height}): draws its sign, press()}], a button for
  // each, in this order.
  constructor(layer, { act, tools }) {
    this.title = el('p', { class: 'wd-place', role: 'status' });
    this.news = el('p', { class: 'wd-notice', role: 'status' });
    this.prompt = el('button', { class: 'wd-prompt', type: 'button', hidden: true, onclick: act });
    this.stick = el('div', { class: 'wd-stick', hidden: true }, [el('div', { class: 'wd-stick-knob' })]);
    this.dark = el('div', { class: 'wd-dark' });
    // A pressed button lets go of the keyboard again, or the next Enter
    // meant for the world would press it once more.
    const button = ({ label, sign, press }) => el('button', { class: 'wd-tool', type: 'button', title: label,
      'aria-label': label, onclick: (event) => { event.currentTarget.blur(); press(); } },
    [picture(TOOL.width, TOOL.height, sign)]);
    this.tools = el('nav', { class: 'wd-tools', 'aria-label': 'What you carry' }, tools.map(button));
    layer.append(this.dark, this.stick, this.title, this.news, this.prompt, this.tools);
    this.timers = {};
  }

  // Show `text` in `node` for a while.
  flash(node, text, seconds) {
    node.textContent = text;
    node.classList.add('wd-shown');
    clearTimeout(this.timers[node.className]);
    this.timers[node.className] = setTimeout(() => node.classList.remove('wd-shown'), seconds * 1000);
  }

  place(text) {
    this.flash(this.title, text, TITLE_SECONDS);
  }

  notice(text) {
    this.flash(this.news, text, NOTICE_SECONDS);
  }

  // What the player can do right here ('' for nothing).
  offer(text) {
    if (this.prompt.textContent !== text) this.prompt.textContent = text;
    this.prompt.hidden = text === '';
  }

  // How far up that button reaches from where it stands (the window's
  // bottom, or whatever lies there), in CSS pixels (as the style sheet lays
  // it out: its place, its height, its border).
  bottom() {
    return PROMPT_REACH;
  }

  // How far down from the window's top the buttons reach, in CSS pixels:
  // what must not be hidden is kept below that.
  top() {
    const bottom = this.tools.getBoundingClientRect().bottom;
    if (bottom > 0) this.reach = bottom;       // hidden for a while (a game is on), they are still counted
    return this.reach || 0;
  }

  // Hide or show everything of the walk (while a game's own window is open).
  rest(resting) {
    this.tools.hidden = resting;
    if (resting) this.offer('');
  }

  // Go dark (true) or light again; resolves when the fade is done.
  fade(dark) {
    this.dark.classList.toggle('wd-shown', dark);
    return new Promise((resolve) => { setTimeout(resolve, FADE_SECONDS * 1000); });
  }

  // Once per frame: put the stick under the thumb that drags it.
  frame(stick) {
    this.stick.hidden = !stick || !stick.dragged;
    if (this.stick.hidden) return;
    this.stick.style.left = `${stick.startX}px`;
    this.stick.style.top = `${stick.startY}px`;
    this.stick.firstChild.style.transform = `translate(${stick.x * 40}px, ${stick.y * 40}px)`;
  }
}
