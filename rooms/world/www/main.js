// rooms/world/www/main.js — the page's start: ask the server how things
// stand, then begin the walk. When the start fails, the page says so in one
// sentence instead of staying blank.
//
// This is where the parts of the page meet that know nothing of each other.
// The radio plays beside the game; the tally counts what the player did;
// the bag holds what the player carries; the phone is a frame that knows no
// app. Here the apps are put on the phone, each handed what it shows, and
// the game is handed the phone, the bag, what this browser remembers of the
// places, a way to ask for silence while something of the world sounds (a
// film), and a way to say what happened.

import { api } from './api.js';
import { ankifeedApp } from './apps/ankifeed/app.js';
import { bagApp } from './apps/bag/app.js';
import { chronicles } from './apps/chronicles/app.js';
import { radioApp } from './apps/radio/app.js';
import { settings } from './apps/settings/app.js';
import { stats } from './apps/stats/app.js';
import { Bag } from './engine/bag.js';
import { Game } from './game.js';
import { memory } from './memory.js';
import { Phone } from './phone/phone.js';
import { Radio } from './radio/radio.js';
import { Wishes } from './radio/wishes.js';
import { Tally } from './tally.js';
import { el } from './ui/dom.js';

const TELL_SECONDS = 30;     // how often the room is told what the tally counted

const layer = document.getElementById('wdUi');
const radio = new Radio();
const wishes = new Wishes(radio);

radio.start().then(() => wishes.resume());
api.state()
  .then((state) => {
    const tally = new Tally(state.stats);
    setInterval(() => tally.tell(), TELL_SECONDS * 1000);
    window.addEventListener('pagehide', () => tally.leave());
    // what this browser remembers of the places, and with it what the player carries
    const places = memory('world.places');
    const bag = new Bag(places.recall().bag);
    // The apps on the phone, in the order of its home screen. The settings
    // are handed the others, for what each adds to them.
    const apps = [chronicles(state), radioApp(radio, wishes), stats(tally), bagApp(bag), ankifeedApp(state)];
    const phone = new Phone(layer, [settings(state, apps), ...apps]);
    return new Game(document.getElementById('wdView'), layer, state, {
      phone, bag, places, hush: (on) => radio.hush(on), count: (what, amount) => tally.count(what, amount),
    }).start();
  })
  .catch((error) => {
    layer.append(el('p', { class: 'wd-error wd-start-error', role: 'alert',
      text: error.sentence || 'The world could not be started. Reload the page to try again.' }));
    throw error;
  });
