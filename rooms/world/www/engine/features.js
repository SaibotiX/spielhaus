// rooms/world/www/engine/features.js — what can be done in the places of the
// world: their features, each built from its plan when its grid arrives.
//
// A place holds no logic of its own. A grid's file only says which features
// it has (gridmap.js): a name, a plan and that plan's settings, put on a
// tile by a letter. The plan (www/plans/<name>/) is the logic: its
// plan.json says what a feature may set and with which defaults, and its
// plan.js builds the feature. So a screen, a tile to plant on or a
// container to feed is written once and stands in as many places as name
// it, each with numbers of its own.
//
// What a plan.js offers (its default export):
//   folders?(settings, folder)  the sprites it needs, as folders under www/
//                               (folder(name): one of the grid's own)
//   build(parts)                one feature. parts: {id, name, settings (the
//                               defaults with the grid's own on top), x, y
//                               (its tile), tiles (every tile it lies on:
//                               [{x, y}]; more than one where the plan
//                               stands as an area), address (its grid's id
//                               and its name, grid/name: what the room's
//                               server knows it by), state (what is
//                               remembered of it in this browser: an object
//                               the feature keeps up to date; {} at first),
//                               site (what it may use of the page; see
//                               game.js), find(name) (another feature of
//                               the same grid), tile(x, y) (what its grid
//                               says of a tile: {ground, solid, bare}, or
//                               null where the grid has none), look(folder)
//                               (a sprite it asked for), folder(name)}
// A feature answers whichever of these it needs:
//   step(seconds, player)   the place's clock, while the player is in it
//   offer(player)           what the player can do here now: {label, act(),
//                           x, y (where a mark is drawn), distance}, or null
//   items()                 what is drawn of it: [{sprite, x, y, pose} or
//                           {y, draw(ctx, to)}] (engine/scene.js)
//   blocks()                what of it cannot be walked through: [{x0, y0,
//                           x1, y1}]
//   sight()                 what it wants kept in the window: {rect, lean}
//                           (engine/framing.js), or null; seen(fits) is then
//                           told whether the window holds it
//   frame()                 once per drawn frame while the player is in the
//                           place (what it shows outside the world's picture)
//   enter(), leave()        the player came into the place or left it
//   close()                 its grid is forgotten: let go of what the page
//                           holds for it
// and whatever other features of its grid may ask it for by name (a
// container's `supply`, a screen's `handle`).
//
// A place lives while the player is in it: only the features of the grid
// the player stands in are stepped. What a feature must not lose it keeps in
// its `state`, which outlives the grid being forgotten and, in this browser,
// the visit (memory.js). What must be the same on every device, a plan
// keeps in the room instead and asks its server for (a pond: plans/pond).
//
// How a plan's features stand is said in its plan.json (`stands`): once,
// many (every tile that carries the letter is a feature of its own) or
// area (all of those tiles are one feature: a pond).

import { spriteFolder } from './gridmap.js';

const KEEP_SECONDS = 5;      // how often what is remembered is written down

function defaults(about) {
  const values = {};
  for (const [name, rule] of Object.entries(about.settings || {})) {
    if ('default' in rule) values[name] = rule.default;
  }
  return values;
}

export class Features {
  // loadPlan(name): answers {about: its plan.json, plan: its plan.js's
  // default export}; sprite(folder): fetches a sprite and answers it; site:
  // what a feature may use of the page; store: {recall, remember}; bag: the
  // player's (its contents are remembered along).
  constructor({ loadPlan, sprite, site, store, bag }) {
    Object.assign(this, { loadPlan, sprite, site, store, bag });
    this.plans = new Map();      // name -> Promise of {about, plan}
    this.built = new Map();      // a grid's id -> its features, in the grid's order
    const kept = store.recall();
    this.states = kept.features && typeof kept.features === 'object' ? kept.features : {};
    this.here = null;            // the id of the grid the player is in
    this.since = 0;
  }

  plan(name) {
    if (!this.plans.has(name)) {
      const loading = this.loadPlan(name);
      loading.catch(() => this.plans.delete(name));      // the next grid that names it tries again
      this.plans.set(name, loading);
    }
    return this.plans.get(name);
  }

  // A grid's data came in: fetch what its features need and build them.
  // The grid is ready only after this, so nothing of it is drawn half.
  async prepare(grid) {
    this.drop(grid.id);
    if (grid.features.length === 0) return;
    const folder = (name) => spriteFolder(grid.id, name);
    const named = new Map();
    const find = (name) => named.get(name) || null;
    const looks = new Map();
    const look = (path) => looks.get(path);
    const drafts = [];
    const areas = new Map();     // the name of a feature that lies on many tiles -> its draft
    for (const spec of grid.features) {
      const { about, plan } = await this.plan(spec.plan);
      const tile = { x: spec.x, y: spec.y };
      if (areas.has(spec.name)) {
        areas.get(spec.name).tiles.push(tile);
        continue;
      }
      const settings = { ...defaults(about), ...spec.settings };
      const folders = plan.folders ? plan.folders(settings, folder) : [];
      await Promise.all(folders.map(async (path) => looks.set(path, await this.sprite(path))));
      const draft = { spec, plan, settings, tiles: [tile] };
      if (about.stands === 'area') areas.set(spec.name, draft);
      drafts.push(draft);
    }
    const features = drafts.map(({ spec, plan, settings, tiles }) => {
      if (!this.states[spec.id]) this.states[spec.id] = {};
      const feature = plan.build({ id: spec.id, name: spec.name, settings, x: spec.x, y: spec.y, tiles,
        address: `${grid.id}/${spec.name}`, state: this.states[spec.id], site: this.site, find,
        tile: (x, y) => grid.cell(x, y), look, folder });
      if (!named.has(spec.name)) named.set(spec.name, feature);
      return feature;
    });
    this.built.set(grid.id, features);
    if (this.here === grid.id) this.each(grid.id, 'enter');
  }

  // A grid is forgotten (or about to be built anew): its features let go.
  drop(gridId) {
    if (!this.built.has(gridId)) return;
    if (this.here === gridId) this.each(gridId, 'leave');
    this.each(gridId, 'close');
    this.built.delete(gridId);
  }

  of(grid) {
    return (grid && this.built.get(grid.id)) || [];
  }

  each(gridId, what, ...told) {
    for (const feature of this.built.get(gridId) || []) if (feature[what]) feature[what](...told);
  }

  // One step of the clock. here: the grid the player stands in (or null).
  step(seconds, here, player) {
    const id = here ? here.id : null;
    if (id !== this.here) {
      if (this.here !== null) this.each(this.here, 'leave');
      this.here = id;
      if (id !== null) this.each(id, 'enter');
    }
    if (id !== null) this.each(id, 'step', seconds, player);
    this.since += seconds;
    if (this.since >= KEEP_SECONDS) this.keep();
  }

  // What the player can do right here: the nearest offer, or null.
  offer(here, player) {
    let best = null;
    for (const feature of this.of(here)) {
      const offer = feature.offer ? feature.offer(player) : null;
      if (offer && (!best || offer.distance < best.distance)) best = offer;
    }
    return best;
  }

  // What cannot be walked through, of the features of `grids`.
  blocks(grids) {
    const boxes = [];
    for (const grid of grids) {
      for (const feature of this.of(grid)) if (feature.blocks) boxes.push(...feature.blocks());
    }
    return boxes;
  }

  // What is drawn, of the features of `grids`.
  items(grids) {
    const items = [];
    for (const grid of grids) {
      for (const feature of this.of(grid)) if (feature.items) items.push(...feature.items());
    }
    return items;
  }

  // What the place the player is in wants kept in the window: {rect, lean,
  // seen(fits)}, or null.
  sight(here) {
    for (const feature of this.of(here)) {
      const sight = feature.sight ? feature.sight() : null;
      if (sight) return { ...sight, seen: (fits) => feature.seen && feature.seen(fits) };
    }
    return null;
  }

  // Once per drawn frame.
  frame(here) {
    if (here) this.each(here.id, 'frame');
  }

  // Write down what is remembered: every feature's state and the bag.
  keep() {
    this.since = 0;
    this.store.remember({ features: this.states, bag: this.bag.state });
  }
}
