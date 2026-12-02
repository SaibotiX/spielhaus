// rooms/world/www/plans/container/plan.js — the plan "container": something
// the player feeds with what is carried in the bag, and whose content
// another feature of the place runs on (a screen plays while its lamp is
// fed). The container only holds and tells; what running on it means is
// the business of whoever draws from it (its `supply`, supply.js).
//
// A feature of this plan sets `name` (what it is called: "lamp"), `takes`
// (the kind of thing it is fed with: a crop's name), `each` (how much one
// of them adds), `holds` (how much fits), `start` (what it holds when the
// player first comes) and `sprite` (its picture, one of the grid's own:
// its frames show it from empty to full).

import { footprint } from '../../engine/world.js';
import { Supply } from './supply.js';

const REACH = 1.6;           // tiles from its tile's middle within which it can be fed

export default {
  folders: (settings, folder) => [folder(settings.sprite)],

  build({ settings, x, y, state, site, look, folder }) {
    const sprite = look(folder(settings.sprite));
    const supply = new Supply(settings, state);
    const foot = { x: x + 0.5, y: y + 1 };
    const { name, takes } = settings;
    const full = () => `${Math.round(supply.share * 100)}% full`;
    const feed = () => {
      const fed = supply.feed(site.bag.count(takes));
      site.bag.take(takes, fed);
      site.notice(fed > 0 ? `The ${name} took ${fed} ${takes}. It is ${full()}.`
        : `The ${name} is full: it takes no more ${takes} for now.`);
    };
    const tell = () => site.notice(supply.empty ? `The ${name} is empty. It is fed with ${takes}.`
      : `The ${name} is ${full()}. It is fed with ${takes}.`);
    return {
      // what a neighbour that runs on it may use: its name, what it takes, its supply
      name,
      takes,
      supply,
      offer(player) {
        const distance = Math.hypot(player.x - foot.x, player.y - (foot.y - 0.5));
        if (distance > REACH) return null;
        const carried = site.bag.count(takes) > 0;
        return { label: carried ? `Feed the ${name}` : `Look at the ${name}`, act: carried ? feed : tell,
          x: foot.x, y: foot.y - 0.1, distance };
      },
      items: () => [{ sprite, x: foot.x, y: foot.y, pose: { frame: Math.round(supply.share * (sprite.frames - 1)) } }],
      blocks: () => footprint(sprite, foot.x, foot.y),
    };
  },
};
