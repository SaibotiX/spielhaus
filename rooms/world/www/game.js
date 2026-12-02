// rooms/world/www/game.js — the walk: the player's character in the world,
// from waking up in the house to standing in front of an opponent.
//
// This is where the engine's parts meet. Each step of the clock moves the
// player by what the hands say, lets the animals stroll, the features of
// the place the player is in live (engine/features.js) and the camera
// follow; each frame keeps the grids and the floor around the window ready
// and draws. Three things end a stretch of walking: a door (the screen
// fades and the walk goes on in another place), an opponent who bars the way
// (its game is fetched and played; the walk rests until it is over), and a
// window that a feature opens (a projector's).
//
// The phone ends nothing (phone/phone.js; main.js puts the apps on it). The
// player takes it out and walks on with it in hand: the walk only makes
// room, so that the player stands in the middle of what the phone and what
// lies beside it leave free of the window, puts the phone aside while a game
// has the screen, and tells it when a window of the game lies over it.
//
// What the walk hands a feature of a place to use (its `site`): {bag: what
// the player carries (engine/bag.js); layer: where windows and whatever
// else lies over the world go; open(opener): open a window of the game,
// opener(layer, onclose) answering what ui/window.js answers, false while
// none can be opened; notice(text): a line of news; hush(on): ask whatever
// else of the page makes sound to be silent meanwhile; count(what, amount):
// say that something happened that may be counted (tally.js)}.

import { file } from './api.js';
import { Walker, Wanderer } from './engine/actors.js';
import { Camera } from './engine/camera.js';
import { Features } from './engine/features.js';
import { frame } from './engine/framing.js';
import { Ground } from './engine/ground.js';
import { Input } from './engine/input.js';
import { run } from './engine/loop.js';
import { generator, placeSeed } from './engine/rng.js';
import { drawScene } from './engine/scene.js';
import { loadSprite } from './engine/sprites.js';
import { World } from './engine/world.js';
import { Hud } from './ui/hud.js';

const BAR_TILES = 1.5;       // an opponent bars the way this far to every side of it
const MEET_TILES = 2.3;      // and speaks up when the player comes this near
const REARM_TILES = 3.3;     // and again only after the player was this far off
const TALK_TILES = 1.6;      // a beaten opponent can be talked to from this near
const IDLE_FRAMES_PER_SECOND = 7;

export class Game {
  // canvas: where the world is drawn; layer: where windows go; state: the
  // server's answer to /world/api/state; page: what else the page has that
  // the walk meets: {phone: the Phone; bag: what the player carries
  // (engine/bag.js); places: {recall, remember}, what this browser remembers
  // of the places; hush(on): asks whatever makes sound beside the game to be
  // silent; count(what, amount): counts what the player did}.
  constructor(canvas, layer, state, page) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.layer = layer;
    this.state = state;
    this.camera = new Camera();
    this.world = new World(state.atlas, (id) => file(`world/grids/${id}/grid.json`));
    this.ground = new Ground(this.world);
    this.input = new Input(canvas, (name) => this.pressed(name));
    this.phone = page.phone;
    this.count = page.count;
    this.hud = new Hud(layer, {
      act: () => this.pressed('act'),
      tools: [{ label: 'Phone', sign: (ctx, box) => this.phone.sign(ctx, box), press: () => this.pressed('phone') }],
    });
    this.beaten = new Set(state.badges.map((badge) => badge.encounter));
    this.animals = [];         // {place, wanderer}
    this.window = null;        // the open window of the game, if any
    this.resting = false;      // a door or a game has the screen
    this.space = null;
    this.outside = null;
    this.offered = null;       // what can be done right here: {label, act(), x?, y?}
    this.framed = false;       // the window holds what the place wants kept in sight
    this.covered = { top: 0, bottom: 0, left: 0, right: 0 };   // tiles at the window's edges that something lies over
    this.title = null;
    this.seconds = 0;
    this.bag = page.bag;
    this.features = new Features({
      store: page.places, bag: this.bag,
      loadPlan: async (name) => ({ about: await file(`plans/${name}/plan.json`),
        plan: (await import(`./plans/${name}/plan.js`)).default }),
      sprite: (folder) => this.world.sprite(folder),
      site: {
        bag: this.bag, layer,
        open: (opener) => this.open(opener),
        notice: (text) => this.hud.notice(text),
        hush: page.hush,
        count: page.count,
      },
    });
    this.phone.watch(() => this.room());
    this.world.furnish = (grid) => this.features.prepare(grid);
    this.world.dropped = (place) => this.features.drop(place.id);
    this.world.arrived = (place) => this.arrived(place);
    this.world.failed = () => this.hud.notice('A part of the world could not be fetched. Walking on tries again.');
  }

  async start() {
    this.player = new Walker(await loadSprite('characters/player'), 0, 0);
    this.resize();
    window.addEventListener('resize', () => this.resize());
    window.addEventListener('pagehide', () => this.features.keep());
    await this.arrive(this.state.atlas.start, 0);
    run((seconds) => this.step(seconds), (part) => this.draw(part));
  }

  resize() {
    const size = this.camera.resize(window.innerWidth, window.innerHeight, window.devicePixelRatio || 1);
    this.canvas.width = size.width;
    this.canvas.height = size.height;
    this.room();
  }

  // What lies over the window's edges: the game's buttons at its top and
  // bottom, and the phone's bodies wherever they lie (the phone itself at a
  // side, what lies beside it at the bottom or the top). The window on the
  // world makes room by that much (engine/framing.js), and so does what
  // lies over it (world.css).
  room() {
    const { camera, hud, layer } = this;
    const cover = this.phone.cover();
    this.covered = { top: camera.tilesOf(Math.max(hud.top(), cover.top)), bottom: camera.tilesOf(hud.bottom() + cover.bottom),
      left: camera.tilesOf(cover.left), right: camera.tilesOf(cover.right) };
    for (const [edge, pixels] of Object.entries(cover)) layer.style.setProperty(`--wd-room-${edge}`, `${pixels}px`);
  }

  // Put the player on a grid's spawn and have the floor around it drawn.
  async arrive({ grid, spawn }, facing) {
    const place = this.world.place(grid);
    await this.world.enter(place.space);
    const spot = (await this.world.fetch(place)).spawns[spawn];
    this.space = place.space;
    this.player.place(spot.x, spot.y, facing);
    this.camera.snap(spot.x, spot.y);
    this.world.attend(this.space, this.camera.view());
    while (this.ground.tend(this.space, this.camera.view(), this.camera.scale)) { /* every chunk near */ }
  }

  // A grid's data came in: its part of the floor is drawn anew, and its
  // animals appear, each at a spot that belongs to the grid's own shape.
  arrived(place) {
    this.ground.forget(place.space, place.rect);
    const grid = place.grid;
    this.animals = this.animals.filter((animal) => animal.place !== place);
    const chance = generator(placeSeed(grid.x, grid.y, 11));
    for (const { kind, count } of grid.wildlife) {
      const sprite = this.world.sprites.get(`characters/wildlife/${kind}`);
      for (let made = 0, tries = 0; made < count && tries < count * 40; tries += 1) {
        const x = grid.x + Math.floor(chance() * grid.width);
        const y = grid.y + Math.floor(chance() * grid.height);
        if (this.world.blocked(place.space, x, y)) continue;
        this.animals.push({ place, wanderer: new Wanderer(sprite, x + 0.5, y + 0.5, placeSeed(x, y, made)) });
        made += 1;
      }
    }
  }

  walking() {
    return !this.resting && !this.window;
  }

  // The grid the player stands in (a trail is one too), or null.
  here() {
    const found = this.world.at(this.space, Math.floor(this.player.x), Math.floor(this.player.y));
    return found ? found.grid : null;
  }

  step(seconds) {
    this.seconds += seconds;
    const { player, world, space } = this;
    const walking = this.walking();
    this.input.frozen = !walking;
    const solid = (x, y) => world.blocked(space, x, y);
    const boxes = world.blocksNear(space, player.x, player.y);
    boxes.push(...this.features.blocks(world.grids(space)));
    for (const encounter of this.encounters()) {
      if (!this.beaten.has(encounter.id)) {
        boxes.push({ x0: encounter.x - BAR_TILES, x1: encounter.x + BAR_TILES,
          y0: encounter.y - BAR_TILES, y1: encounter.y + BAR_TILES });
      }
    }
    const from = { x: player.x, y: player.y };
    player.step(seconds, this.input.direction(), solid, boxes);
    this.count('steps', Math.hypot(player.x - from.x, player.y - from.y));     // a step is a tile walked
    this.animals = this.animals.filter((animal) => animal.place.state === 'ready');
    for (const { place, wanderer } of this.animals) {
      if (place.space === space) wanderer.step(seconds, (x, y) => !place.grid.cell(x, y) || solid(x, y));
    }
    // a place lives while the player is in it, and rests with the walk
    const here = this.resting ? null : this.here();
    this.features.step(seconds, here, player);
    const sight = this.features.sight(here);
    const look = frame({ ...this.camera.tiles(), ...this.covered }, player, sight, this.framed);
    this.framed = look.fits;
    if (sight) sight.seen(look.fits);
    this.camera.follow(look.x, look.y, seconds);
    if (!walking) return;
    const door = world.doorAt(space, Math.floor(player.x), Math.floor(player.y));
    if (door) {
      this.through(door);
    } else {
      this.outside = { x: player.x, y: player.y };    // the last spot that was no door
      this.lookAround(here);
    }
  }

  *encounters() {
    for (const grid of this.world.grids(this.space)) yield* grid.encounters;
  }

  // What is near: an opponent in the way starts its game by itself; a beaten
  // one can be talked to, and a feature of the place offers what can be
  // done at it. One thing is offered at a time: the button says which.
  lookAround(here) {
    const { player } = this;
    let offered = null;
    for (const encounter of this.encounters()) {
      if (this.beaten.has(encounter.id)) {
        if (Math.hypot(player.x - encounter.rest.x, player.y - encounter.rest.y) < TALK_TILES) {
          offered = { label: 'Talk', act: () => this.meet(encounter) };
        }
        continue;
      }
      const distance = Math.hypot(player.x - encounter.x, player.y - encounter.y);
      if (distance > REARM_TILES) encounter.waited = false;
      if (distance < MEET_TILES && !encounter.waited) this.meet(encounter);
    }
    this.offered = offered || this.features.offer(here, player);
    this.hud.offer(this.offered ? this.offered.label : '');
  }

  pressed(name) {
    if (name === 'menu') {
      if (this.window) { if (this.window.closable) this.window.close(); } else if (this.walking()) this.phone.escape();
    } else if (name === 'phone' && this.walking()) this.phone.toggle();
    else if (name === 'act' && this.offered && this.walking()) this.offered.act();
  }

  // Open a window of the game (a feature's): opener(layer, onclose) answers
  // what ui/window.js answers. Answers whether it was opened.
  open(opener) {
    if (!this.walking()) return false;
    // what the phone shows is out of sight under the window
    this.phone.shade(true);
    try {
      this.window = opener(this.layer, () => {
        this.window = null;
        this.phone.shade(false);
      });
    } catch (error) {
      this.phone.shade(false);
      throw error;
    }
    return true;
  }

  async through(door) {
    this.resting = true;
    this.hud.rest(true);
    await this.hud.fade(true);
    try {
      // into a room one looks up at it, out of it down the path
      await this.arrive(door.to, this.world.place(door.to.grid).space === 'overworld' ? 0 : 3);
    } catch (error) {
      this.hud.notice(error.sentence || 'The door would not open. Try again.');
      this.player.place(this.outside.x, this.outside.y);    // off the door, or it would open again at once
    }
    await this.hud.fade(false);
    this.hud.rest(false);
    this.resting = false;
  }

  // Play an encounter's game. The game owns the screen until it is over and
  // answers {won, badges?, record?}.
  async meet(encounter) {
    this.resting = true;
    this.hud.rest(true);
    this.phone.rest(true);
    encounter.waited = true;
    try {
      const game = await import(`./games/${encounter.game}/game.js`);
      const outcome = await game.play({
        layer: this.layer, state: this.state, encounter, rematch: this.beaten.has(encounter.id),
        opponent: this.world.sprites.get(encounter.folder), player: this.player.sprite,
      });
      if (outcome.badges) this.state.badges = outcome.badges;
      if (outcome.record) this.state.record = outcome.record;
      if (outcome.won) this.beaten.add(encounter.id);
    } catch (error) {
      this.hud.notice(error.sentence || 'The game could not be started. Walk up again to retry.');
    }
    this.phone.rest(false);
    this.hud.rest(false);
    this.resting = false;
  }

  draw(part) {
    const { camera, world, space, hud } = this;
    camera.look(part);
    world.attend(space, camera.view());
    this.ground.tend(space, camera.view(), camera.scale);
    const frame = Math.floor(this.seconds * IDLE_FRAMES_PER_SECOND);
    const actors = [this.player.pose(part)];
    for (const { place, wanderer } of this.animals) if (place.space === space) actors.push(wanderer.pose(part));
    for (const encounter of this.encounters()) {
      const spot = this.beaten.has(encounter.id) ? encounter.rest : encounter;
      actors.push({ sprite: world.sprites.get(encounter.folder), x: spot.x, y: spot.y + 0.3, pose: { frame } });
    }
    actors.push(...this.features.items(world.grids(space)));
    const at = this.walking() ? this.offered : null;
    const mark = at && at.x !== undefined ? { x: at.x, y: at.y, seconds: this.seconds } : null;
    drawScene(this.ctx, { camera, ground: this.ground, space, color: world.spaces[space].color, actors, mark });
    const here = this.here();
    this.features.frame(this.resting ? null : here);
    hud.frame(this.input.stick);
    // a trail has no name: the last place's name stands until the next place
    if (here && here.title && here.title !== this.title) {
      this.title = here.title;
      hud.place(this.title);
    }
  }
}
