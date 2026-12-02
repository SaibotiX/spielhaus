// rooms/world/www/ui/guest.js — a window that shows another room of the
// house: that room's own page, in a frame as large as the screen allows,
// under a strip of the game's own with a line that says how things stand
// and the button that closes the window. The reading game shows the
// KOReader room this way, and a place where cards are done the Anki room.
//
// The frame is the other room's page itself and not a copy of it: it looks
// and behaves as that room does, and whatever is changed there is changed
// here. This room builds no reader and no cards of its own. The frame is
// made only once whoever opened the window says that the room can be shown
// (show): a page that may not be framed, or a login that ran out, would
// only show a browser's error. Until then, and whenever the room cannot be
// asked, the window says in a sentence what is wrong and offers the way to
// that room's login.

import { el } from './dom.js';

// Open the window in `layer`. {title; guest: the other room's name, for
// the frame; page: the address of its page; login: {address, label}, the
// link offered when the player is not logged in there; closing: what the
// closing button says; leave(): called when the window is being closed,
// before it goes (it may answer a promise; what it answers is handed on);
// onclose(left): called once the window is gone}. Answers {tell(text,
// reached?): the line under the title (reached: in the colour of a goal
// that is met); say(text, offerLogin?): a sentence over the frame ('' for
// none); show(): show the room's page; hide(): take it away again;
// close(); closable; open: whether it is still there}.
export function openGuest(layer, { title, guest, page, login, closing, leave = () => {}, onclose = () => {} }) {
  let open = true;
  const line = el('p', { class: 'wd-guest-line', role: 'status' });
  const note = el('p', { class: 'wd-guest-note', role: 'status', hidden: true });
  const link = el('a', { class: 'wd-button', href: login.address, target: '_blank', rel: 'noopener',
    text: login.label, hidden: true });
  const done = el('button', { class: 'wd-button wd-main', type: 'button', text: closing });
  const frame = el('iframe', { class: 'wd-guest-frame', title: guest, allow: 'fullscreen', hidden: true });
  frame.addEventListener('load', () => { if (!frame.hidden) frame.contentWindow.focus(); });
  const close = async () => {
    if (!open) return;
    open = false;
    done.disabled = true;
    const left = await leave();
    root.remove();
    onclose(left);
  };
  done.addEventListener('click', close);
  const root = el('div', { class: 'wd-backdrop wd-guest-back' }, [
    el('section', { class: 'wd-window wd-guest', role: 'dialog', 'aria-label': title }, [
      el('header', { class: 'wd-guest-bar' }, [
        el('div', { class: 'wd-guest-what' }, [el('h2', { class: 'wd-window-title', text: title }), line]),
        done,
      ]),
      el('div', { class: 'wd-guest-notes' }, [note, link]),
      frame,
    ]),
  ]);
  // a click on the strip must not leave the keys with the strip: they are
  // the other room's (a page turned, a card answered)
  root.addEventListener('click', (event) => {
    if (event.target !== done && event.target !== link && !frame.hidden) frame.contentWindow.focus();
  });
  layer.append(root);
  return {
    closable: true,
    close,
    get open() { return open; },
    tell(text, reached = false) {
      if (line.textContent !== text) line.textContent = text;
      line.classList.toggle('wd-guest-reached', reached);
    },
    say(text, offerLogin = false) {
      note.textContent = text;
      note.hidden = text === '';
      link.hidden = !offerLogin;
    },
    show() {
      if (!frame.hidden) return;
      frame.hidden = false;
      frame.src = page;
    },
    hide() {
      frame.hidden = true;
      frame.removeAttribute('src');
    },
  };
}
