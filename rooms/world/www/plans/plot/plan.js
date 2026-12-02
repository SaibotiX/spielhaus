// rooms/world/www/plans/plot/plan.js — the plan "plot": a tile to plant on.
// The player plants a crop on it, waters it when it is thirsty and harvests
// it when it is ripe; what is harvested goes into the bag, to be carried to
// wherever the place needs it (a container, as a rule).
//
// A feature of this plan sets `crop` (a folder of crops/: its pictures and
// its numbers) and may set `pace` (how fast things grow in this place; 1 is
// the crop's own speed). The rules are plot.js's; here they meet the player,
// the bag and the picture. The tile's own look is the grid's: it lays
// plans/plot/soil on it, or whatever ground it likes.

import { Plot } from './plot.js';

const REACH = 1.1;           // tiles from the tile's middle within which it can be worked on
const LABELS = { plant: 'Plant', water: 'Water', harvest: 'Harvest' };

const cropFolder = (settings) => `plans/plot/crops/${settings.crop}`;

export default {
  folders: (settings) => [cropFolder(settings)],

  build({ settings, x, y, state, site, look }) {
    const sprite = look(cropFolder(settings));
    const crop = sprite.def.options;
    const plot = new Plot(crop, state, settings.pace);
    const middle = { x: x + 0.5, y: y + 0.5 };
    const acts = {
      plant: () => plot.plant(),
      water: () => plot.water(),
      harvest() {
        // The bag knows the harvest by the crop's name; a container takes it
        // by that name. A harvest is taken whole or stays on its plant: what
        // did not fit into the bag would be lost.
        const { bag } = site;
        if (bag.free(settings.crop, crop.carry) < crop.harvest) {
          site.notice(`Your bag has no room for this harvest (${bag.count(settings.crop)} ${crop.word}). Bring them to where they are needed first.`);
          return;
        }
        const taken = plot.harvest();
        bag.add(settings.crop, taken, { word: crop.word, room: crop.carry });
        site.count(`harvested.${settings.crop}`, taken);
      },
    };
    return {
      step: (seconds) => plot.step(seconds),
      offer(player) {
        const task = plot.task;
        const distance = Math.hypot(player.x - middle.x, player.y - middle.y);
        if (!task || distance > REACH) return null;
        return { label: LABELS[task], act: acts[task], x: middle.x, y: middle.y + 0.2, distance };
      },
      items() {
        if (plot.empty) return [];
        return [{ sprite, x: middle.x, y: y + 0.9,
          pose: { frame: plot.frame(sprite.frames), variant: plot.thirsty ? 1 : 0 } }];
      },
    };
  },
};
