// rooms/world/www/apps/settings/app.js — the phone's Settings: what the
// player chooses about the room, sorted into pages. The first screen names
// the pages; each page is a screen of its own (~/settings/sources,
// ~/settings/ai).
//
// A page holds no choices of its own but what is the world's as a whole
// (whether the AI may be used). Everything else is brought by whoever it
// belongs to, as a part: part(box, {state, say}) fills `box`, a section of
// the page, and tells trouble with say(sentence); it may answer a promise.
// Parts come from three places: a game's options.js (its `settings`: {page:
// part}), a plan's options.js (the same; the room names the plans that have
// one) and an app of the phone (its `settings`). So a new game, plan or app
// brings its choices along, and nothing here changes. A choice
// is sent to the server at once, and the page shows what the server then
// says: what is on the screen is what is in force.

import { api } from '../../api.js';
import { lead } from '../../phone/kit.js';
import { drawPolybar, polybar, regular } from '../../shapes/polybar.js';
import { LINE } from '../../shapes/colors.js';
import { el } from '../../ui/dom.js';

// The pages, in the order of the first screen. A new kind of choice that
// fits none of them gets a page here; its parts name it by its id.
const PAGES = [
  { id: 'sources', name: 'Sources', about: 'The books your words and your readings are taken from.' },
  { id: 'ai', name: 'The AI', about: 'Whether it may be asked, and what it is asked for.' },
];
const STEEL = ['#eef1f6', '#b4bac7', '#8d93a3'];
const NOT_FETCHED = 'A part of the settings could not be fetched. Open this screen again to retry.';
const AI_ABOUT = 'An answer counts against your Claude plan\'s usage, and nothing of what is sent is kept. '
  + 'Without the AI the games go on from your books alone.';

// The app's sign: a nut, an impossible hexagon.
function sign(ctx, { x, y, size }) {
  const shape = polybar(regular(6, x + size / 2, y + size / 2, size / 2, 1 / 12), size * 0.2);
  drawPolybar(ctx, { shape, colors: STEEL, line: LINE, lineWidth: 1.6 });
}

// The world's own part of the page "ai": the switch, and whether the AI
// room can be asked right now.
function aiSwitch(box, { state, say }) {
  const check = el('input', { id: 'wdAi', type: 'checkbox', class: 'wd-check' });
  check.checked = state.options.ai;
  check.addEventListener('change', async () => {
    try {
      state.options = (await api.setOptions({ ai: check.checked })).options;
      say('');
    } catch (error) {
      say(error.sentence);
    }
    check.checked = state.options.ai;
  });
  box.append(
    el('label', { for: 'wdAi', class: 'wd-label wd-check-label' }, [check, el('span', { text: 'Use the AI' })]),
    el('p', { class: 'wd-muted', text: state.ai.sentence }),
    el('p', { class: 'wd-muted', text: AI_ABOUT }),
  );
}

const OWN = { ai: aiSwitch };

// The app (phone/phone.js says what one is). state: the server's answer to
// /world/api/state; apps: the other apps on the phone, for their parts.
export function settings(state, apps = []) {
  let brought = null;          // every game's and plan's options.js, fetched once
  const fromOthers = () => {
    brought = brought || Promise.all([
      ...state.games.map((name) => import(`../../games/${name}/options.js`)),
      ...state.plans.map((name) => import(`../../plans/${name}/options.js`))]);
    brought.catch(() => { brought = null; });    // the next page tries again
    return brought;
  };

  const page = (id) => (view) => {
    const trouble = el('p', { class: 'wd-error', role: 'alert' });
    const say = (sentence) => { trouble.textContent = sentence; };
    const add = (part) => {
      const box = el('div', { class: 'wd-option' });
      trouble.before(box);
      Promise.resolve().then(() => part(box, { state, say })).catch((error) => {
        box.remove();
        say(error.sentence || NOT_FETCHED);
      });
    };
    view.body.append(trouble);
    if (OWN[id]) add(OWN[id]);
    fromOthers().then((modules) => {
      const parts = [...modules, ...apps].map((from) => from.settings && from.settings[id]);
      parts.filter(Boolean).forEach(add);
    }).catch(() => say(NOT_FETCHED));
  };

  const first = (view) => {
    view.body.append(
      ...PAGES.map(({ id, name, about }) => lead({ label: name, about, press: () => view.go(`settings/${id}`) })),
      el('form', { method: 'post', action: '/world/logout', class: 'wd-buttons' }, [
        el('button', { type: 'submit', class: 'wd-button wd-quiet', text: 'Log out' })]),
    );
  };

  return {
    id: 'settings',
    name: 'Settings',
    sign,
    screens: Object.fromEntries([['', { build: first }],
      ...PAGES.map(({ id, name }) => [id, { title: name, build: page(id) }])]),
  };
}
