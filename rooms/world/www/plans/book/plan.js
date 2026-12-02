// rooms/world/www/plans/book/plan.js — the plan "book": the book in which a
// pond's past is read (window.js): its old trees and the koi it lost. An
// old tree is carried out of the book from here, to be planted in the place
// (the pond's tree does the planting), and put back here when the player
// thinks better of it.
//
// The book keeps nothing itself: everything is its pond's (the feature it
// is `of`, by what that one offers: plans/pond/plan.js). What it looks like
// is the grid's business: the grid puts a thing on the same tile.

import { openBook } from './window.js';

const REACH = 1.6;           // tiles from its tile's middle within which it can be read
const CARRY = 'You carry the old tree. Plant it on plain ground of this place, or put it back here.';

export default {
  build({ settings, x, y, site, find }) {
    const middle = { x: x + 0.5, y: y + 0.5 };
    const pond = () => find(settings.of);
    const carry = (tree) => {
      pond().carried = { id: tree.id };
      site.notice(CARRY);
    };
    const open = () => site.open((layer, onclose) => openBook(layer, { pond: pond(), carry }, onclose));
    const putBack = () => {
      pond().carried = null;
      site.notice('The old tree is back in the book.');
    };
    return {
      offer(player) {
        const distance = Math.hypot(player.x - middle.x, player.y - middle.y);
        if (distance > REACH || !pond()) return null;
        // nearer than a tile under the feet: at the book, the book is meant
        return pond().carried ? { label: 'Put the old tree back', act: putBack, x: middle.x, y: middle.y + 0.45, distance: -1 }
          : { label: 'Read the book', act: open, x: middle.x, y: middle.y + 0.45, distance };
      },
    };
  },
};
