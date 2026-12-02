// rooms/world/www/plans/pond/plan.js — the plan "pond": water in which koi
// live. The pond is fed with cards: every few cards the player answered
// bring a koi, of a kind drawn by chance; a full pond gives its oldest koi
// to its tree, as a brooch; and a day with too few cards costs it its
// rarest. All of that is the room's to decide and to keep (app/pond): the
// page asks which cards were answered and tells the room (keep.js), lets
// the koi swim (swim.js) and draws them (fish.js).
//
// A feature of this plan lies on every tile that carries its letter (the
// grid lays water/ on them). It sets `fed_by` (the feature of the place
// that says which cards were answered: one of the plan "cards"), `each`
// (cards for one koi), `holds` (koi that fit), `daily` (cards a day must
// bring; 0: the pond asks for none) and `stock` (the kinds that may come,
// each with its share: folders of koi/).
//
// What its neighbours may use (a tree that carries its brooches, a book
// that holds its past): keep (the pond as the room knows it), settings,
// word(kind) (what a kind of koi is called), share(kind) (how rare a kind
// is here), source() (the feature that holds the cards), carried
// (the old tree the player carries to plant it out, {id}, or null),
// pictured(kind, width) (a kind's own picture), stamp(koi, radius) (a
// koi's brooch as a small picture, to be drawn in the world),
// portrait(koi, size, brooch?) (a koi or its brooch as a picture for a
// window) and facts(box, koi) (what is known of a koi, shown in `box`).

import { placeSeed } from '../../engine/rng.js';
import { picture } from '../../ui/picture.js';
import { pondApi } from './api.js';
import { stamp } from './brooch.js';
import { broochPicture, koiPicture, showFacts } from './facts.js';
import { drawSwimming, shadowOf, skin } from './fish.js';
import { Keep, news, standing } from './keep.js';
import { Shoal, Water } from './swim.js';
import { openPond } from './window.js';

const LONG = 1.8;            // tiles a koi is long
const REACH = 1.35;          // tiles from a water tile's middle within which the pond can be looked at
const DEPTH = { x: 0.07, y: 0.1 };     // where a koi's shadow lies, in tiles
// A koi of a kind the pond no longer stocks is still a koi of the pond: it
// is drawn plain and grey, and called by what it is.
const GONE = { word: 'koi of a kind long gone', about: 'A kind this pond had once.',
  base: ['#dfe3ea', '#b4bac7', '#8d93a3'], head: '#d3d8e0', fins: ['#eef1f6', '#c5cad6', '#9da3b3'] };
const kindFolder = (kind) => `plans/pond/koi/${kind}`;

export default {
  folders: (settings) => Object.keys(settings.stock).map(kindFolder),

  build({ settings, tiles, address, site, find, look }) {
    const sprites = Object.fromEntries(Object.keys(settings.stock).map((kind) => [kind, look(kindFolder(kind))]));
    const optionsOf = (kind) => (sprites[kind] ? sprites[kind].def.options : GONE);
    const all = Object.values(settings.stock).reduce((sum, share) => sum + share, 0);
    const source = () => find(settings.fed_by);
    const keep = new Keep({ api: pondApi(address), source });
    const water = new Water(tiles);
    const basin = water.basin();
    const shoal = new Shoal(water, placeSeed(tiles[0].x, tiles[0].y, tiles.length));
    let present = false;
    let studying = false;      // the cards' window is open: news waits until it is closed
    let waiting = [];          // what happened and was not told yet
    let unwatch = null;
    const word = (kind) => optionsOf(kind).word;

    const pond = {
      keep, settings, word, source,
      carried: null,
      // how many of a hundred koi that come are of `kind`; null for one the pond no longer stocks
      share: (kind) => (settings.stock[kind] ? Math.round((settings.stock[kind] / all) * 1000) / 10 : null),
      // a kind's own picture, `width` CSS pixels wide
      pictured(kind, width) {
        const { size, draw } = sprites[kind].def;
        return picture(width, Math.round((width * size[1]) / size[0]), (ctx) => {
          ctx.scale(width / size[0], width / size[0]);
          draw(ctx, {});
        });
      },
      stamp: (koi, radius) => stamp(optionsOf(koi.kind), koi.id, radius),
      portrait: (koi, size, brooch = false) => (brooch ? broochPicture : koiPicture)(optionsOf(koi.kind), koi, size),
      facts: (box, koi) => showFacts(box, koi, { api: keep.api, options: optionsOf(koi.kind), share: pond.share, source }),
    };
    const tell = () => {
      if (waiting.length === 0 || studying || !present) return;
      site.notice(news(waiting, word, settings.daily));
      waiting = [];
    };
    keep.watch((events, state) => {
      shoal.hold(state.koi);
      waiting.push(...events);
      tell();
    });
    // What the cards' window is told while cards are answered: every look
    // brings the room level and answers how the pond stands, in a line.
    const watched = async (closing) => {
      studying = !closing;
      const events = await keep.level(closing);
      const came = events.filter((event) => event.what === 'came');
      if (closing) tell();
      const now = came.length ? `A ${word(came[came.length - 1].kind)} came to the pond!` : '';
      return [now, standing(keep.state, settings.each, settings.daily)].filter(Boolean).join(' · ');
    };
    // The player came: the pond is brought level. What happened meanwhile is
    // told (the watcher above does); where nothing did, how the day stands.
    const arrive = async () => {
      const events = await keep.level(true);
      if (!present || !keep.state || events.length > 0) return;
      const { today, done, koi } = keep.state;
      if (settings.daily > 0 && today && done < settings.daily && koi.length > 0) {
        site.notice(`Today: ${done} of ${settings.daily} cards. With fewer, the pond loses its rarest koi when the day ends.`);
      }
    };
    const open = () => site.open((layer, onclose) => openPond(layer, pond, onclose));
    // how the pond stands is asked for as soon as the place is near: its
    // tree is seen from afar, and carries its brooches by then
    keep.fetch();

    return Object.assign(pond, {
      enter() {
        present = true;
        if (!unwatch && source() && source().watch) unwatch = source().watch(watched);
        arrive();
      },
      leave() {
        present = false;
        pond.carried = null;     // a tree that was not planted is still in the book
      },
      close() {
        if (unwatch) unwatch();
      },
      step: (seconds) => shoal.step(seconds),
      offer(player) {
        let nearest = null;
        for (const tile of tiles) {
          const distance = Math.hypot(player.x - tile.x - 0.5, player.y - tile.y - 0.5);
          if (distance <= REACH && (!nearest || distance < nearest.distance)) nearest = { tile, distance };
        }
        if (!nearest) return null;
        // further off than what stands at the shore: a tree or a book there is offered first
        return { label: 'Look at the pond', act: open, x: nearest.tile.x + 0.5, y: nearest.tile.y + 0.5,
          distance: nearest.distance + 0.6 };
      },
      // The koi lie in the water: they are drawn before everything that
      // stands at or below the pond's upper shore.
      items: () => [{ y: water.top, draw(ctx, { scale, left, top }) {
        const long = LONG * scale;
        // what of a koi reaches past the water lies under the bank
        ctx.save();
        ctx.beginPath();
        for (const pool of basin) ctx.rect(pool.x0 * scale - left, pool.y0 * scale - top, (pool.x1 - pool.x0) * scale, (pool.y1 - pool.y0) * scale);
        ctx.clip();
        for (const swimmer of shoal.swimmers.values()) {
          if (swimmer.shown === 0) continue;
          const sheet = skin(optionsOf(swimmer.koi.kind), swimmer.koi.id, long);
          const at = { heading: swimmer.heading, long, beat: swimmer.swum * 9, sway: 0.6 + swimmer.speed * 0.9 };
          ctx.globalAlpha = 0.28 * swimmer.shown;
          drawSwimming(ctx, shadowOf(sheet), { ...at, x: (swimmer.x + DEPTH.x) * scale - left, y: (swimmer.y + DEPTH.y) * scale - top });
          ctx.globalAlpha = swimmer.shown;
          drawSwimming(ctx, sheet, { ...at, x: swimmer.x * scale - left, y: swimmer.y * scale - top });
        }
        ctx.restore();
      } }],
    });
  },
};
