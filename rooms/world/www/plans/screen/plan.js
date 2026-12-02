// rooms/world/www/plans/screen/plan.js — the plan "screen": a screen that
// shows the house's films. It is the whole of watching, and belongs to no
// place: any grid that names it gets a screen.
//
// How watching goes. The player chooses a film at the screen's control (a
// feature of the plan "control" that is `of` this screen: a projector). The
// window closes, a countdown runs on the screen, then the film plays there,
// in the world, and the player is free to walk. As long as the window on
// the world can hold both the screen and the player, it does (engine/
// framing.js). Once it cannot, the film plays on in a window of its own in
// the top left corner (popup.js), until the screen is in reach again. When
// the player leaves the place, the film waits.
//
// A feature of this plan may set `shows` (the kinds of film it offers:
// series, movies, tube), `size` (the sheet, in tiles), `raise` (how high
// the sheet hangs), `count` (seconds of countdown) and `runs_on` (a
// container of the same place: the film then plays only while that is fed,
// one of its supply for every second of film).
//
// The parts: showing (what plays, and whether), picture (what the screen
// shows, drawn anywhere), stand (the screen as a thing in the world), popup
// (the film's own window), films + api (the house's films), window (the
// window that opens at the control).

import { el } from '../../ui/dom.js';
import { api, filmAddress } from './api.js';
import { drawPicture } from './picture.js';
import { Popup } from './popup.js';
import { IDLE, NO_SOUND, Showing } from './showing.js';
import { sheetOf, stand } from './stand.js';
import { openScreen } from './window.js';

// The ground under the sheet that cannot be walked on, a tile deep and a
// body's width beyond both of its sides: nobody gets behind the sheet.
const BASE = { deep: 1, beside: 0.6 };
// Where the player stands in the window while the film has its own: a little
// right of and below the middle, clear of the quarter the film covers.
const LEAN = { x: 1 / 12, y: 1 / 12 };

export default {
  build({ settings, x, y, state, site, find }) {
    const [width, height] = settings.size;
    const foot = { x: x + 0.5, y: y + 1 };
    const sheet = sheetOf(foot.x, foot.y, width, height, settings.raise);
    const sprite = stand(width, height, settings.raise);
    const fed = () => (settings.runs_on ? find(settings.runs_on) : null);
    // The element that plays the film is never seen itself (its frames are
    // drawn where the film shows), but it is part of the page: some browsers
    // play nothing that is not.
    const video = el('video', { preload: 'auto', playsinline: true, 'aria-hidden': 'true', tabindex: '-1' });
    Object.assign(video.style, { position: 'absolute', width: '1px', height: '1px', opacity: '0', pointerEvents: 'none' });
    site.layer.prepend(video);
    const showing = new Showing({
      video, address: filmAddress, state, count: settings.count, hush: site.hush,
      supply: settings.runs_on ? { draw: (amount) => fed().supply.draw(amount), get empty() { return fed().supply.empty; } } : null,
      hungry: () => `The ${fed().name} is empty. Feed it, and the film goes on.`,
      // a film that will not play may be a login that ran out: asking the room sends the page there
      failed: () => api.kinds().catch(() => {}),
      soundless: () => site.notice(NO_SOUND),
    });
    const popup = new Popup(site.layer);
    let present = false;
    let seen = true;           // the window on the world holds the screen
    // How long what it runs on still lasts, in words for the window ('' for a screen that just runs).
    const lasts = () => {
      const from = fed();
      if (!from) return '';
      const minutes = Math.floor(from.supply.held / 60);
      const film = minutes >= 1 ? `about ${minutes} more minute${minutes === 1 ? '' : 's'}` : 'less than a minute';
      return from.supply.empty ? `The ${from.name} is empty: the film plays once it is fed with ${from.takes}.`
        : `The ${from.name} lasts for ${film} of film. It is fed with ${from.takes}.`;
    };
    const open = () => site.open((layer, onclose) => openScreen(layer, { showing, shows: settings.shows, lasts }, onclose));
    return {
      showing,
      step: (seconds) => showing.step(seconds),
      enter() {
        present = true;
        showing.enter();
      },
      leave() {
        present = false;
        showing.leave();
        popup.hide();
      },
      close() {
        showing.close();
        popup.remove();
        video.remove();
      },
      // what a control of this screen offers
      handle: () => ({ label: showing.phase === IDLE ? 'Choose a film' : 'The film', act: open }),
      items() {
        const items = [{ sprite, x: foot.x, y: foot.y, pose: {} }];
        if (showing.phase !== IDLE) {
          items.push({ y: foot.y + 0.001, draw(ctx, { scale, left, top }) {
            const box = { x: Math.round(sheet.x0 * scale - left), y: Math.round(sheet.y0 * scale - top),
              width: Math.round(width * scale), height: Math.round(height * scale) };
            const inside = box.x < ctx.canvas.width && box.y < ctx.canvas.height && box.x + box.width > 0 && box.y + box.height > 0;
            if (inside) drawPicture(ctx, box, showing);
          } });
        }
        return items;
      },
      blocks: () => [{ x0: sheet.x0 - BASE.beside, x1: sheet.x1 + BASE.beside, y0: foot.y - BASE.deep, y1: foot.y }],
      sight: () => (present && showing.phase !== IDLE ? { rect: sheet, lean: LEAN } : null),
      seen(fits) {
        seen = fits;
      },
      frame() {
        if (present && showing.phase !== IDLE && !seen) popup.show(showing);
        else popup.hide();
      },
    };
  },
};
