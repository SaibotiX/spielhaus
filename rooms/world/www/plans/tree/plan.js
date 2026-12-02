// rooms/world/www/plans/tree/plan.js — the plan "tree": a tree that carries
// brooches, the koi that left a pond. It stands by its pond and takes a
// brooch whenever the pond gives one; a full tree goes into the pond's book
// and a young one stands in its place. An old tree can be carried out of
// the book and planted on plain ground of the place, where it stands to be
// looked at until it is taken back.
//
// What hangs where is the room's to keep; the tree asks its pond for it
// (the feature it is `of`, by what that one offers: plans/pond/plan.js).
// A feature of this plan sets `of`, `holds` (brooches that fit), `plants`
// (old trees that may stand planted at once) and `sprite` (its picture, one
// of the grid's own: a thing that says where its `crown` is, an ellipse
// {x, y, rx, ry} in its own measure, and has a variant for the standing
// tree and further ones for old trees).

import { footprint } from '../../engine/world.js';
import { places, plantable, radiusFor } from './hang.js';
import { openTree } from './window.js';

const REACH = 1.7;           // tiles from a tree's foot within which it can be looked at
const BROOCH_MOST = 0.19;    // tiles: the largest a brooch is drawn on a tree
const NOT_HERE = 'No tree can stand here: an old tree is planted on plain ground, where nothing else is.';

export default {
  folders: (settings, folder) => [folder(settings.sprite)],

  build({ settings, x, y, site, find, look, folder, tile }) {
    const sprite = look(folder(settings.sprite));
    const { def } = sprite;
    const spots = places(def.crown, settings.holds);
    const radius = radiusFor(spots, BROOCH_MOST);
    const own = tile(x, y);
    const pond = () => find(settings.of);
    const state = () => (pond() && pond().keep.state) || null;
    const footOf = (dx, dy) => ({ x: x + dx + 0.5, y: y + dy + 1 });
    // every tree of the place: the standing one, then the old ones that were planted out
    const standing = () => {
      const now = state();
      const live = { ...footOf(0, 0), old: false, variant: 0, tree: now ? now.tree : { id: 0, brooches: [] } };
      const planted = (now ? now.planted : []).map((tree) => ({ ...footOf(tree.dx, tree.dy), old: true, tree,
        variant: sprite.variants > 1 ? 1 + (tree.id % (sprite.variants - 1)) : 0 }));
      return [live, ...planted];
    };
    // The brooches of one tree, stamped over its crown.
    const hung = (one) => ({ y: one.y + 0.001, draw(ctx, { scale, left, top }) {
      const corner = { x: one.x - def.foot[0], y: one.y - def.foot[1] };
      one.tree.brooches.slice(0, spots.length).forEach((koi, index) => {
        const picture = pond().stamp(koi, radius * scale);
        if (!picture) return;
        ctx.drawImage(picture, Math.round((corner.x + spots[index].x) * scale - left - picture.width / 2),
          Math.round((corner.y + spots[index].y) * scale - top - picture.height / 2));
      });
    } });
    const lookAt = (one) => () => site.open((layer, onclose) => openTree(layer, { pond: pond(), tree: one.tree,
      holds: settings.holds, back: () => pond().keep.takeBack(one.tree.id) }, onclose));
    // While an old tree is carried: the tile under the player, and whether it takes a tree.
    const planting = (player) => {
      const at = { x: Math.floor(player.x), y: Math.floor(player.y) };
      const [dx, dy] = [at.x - x, at.y - y];
      const fits = plantable(tile(at.x, at.y), own, dx, dy, state().planted);
      const plant = async () => {
        const tree = pond().carried;
        try {
          await pond().keep.plant(tree.id, dx, dy);
          pond().carried = null;
          site.notice('The old tree stands here now. Look at it for its brooches, or take it back into the book.');
        } catch (error) {
          if (!error.sentence) throw error;
          site.notice(error.sentence);
        }
      };
      return { label: fits ? 'Plant the old tree here' : 'No room for a tree here', act: fits ? plant : () => site.notice(NOT_HERE),
        x: at.x + 0.5, y: at.y + 0.5, distance: 0 };
    };

    return {
      offer(player) {
        if (!state()) return null;
        if (pond().carried) return planting(player);
        let best = null;
        for (const one of standing()) {
          const distance = Math.hypot(player.x - one.x, player.y - (one.y - 0.4));
          if (distance <= REACH && (!best || distance < best.distance)) {
            best = { label: one.old ? 'Look at the old tree' : 'Look at the tree', act: lookAt(one), x: one.x, y: one.y - 0.05, distance };
          }
        }
        return best;
      },
      items: () => standing().flatMap((one) => [{ sprite, x: one.x, y: one.y, pose: { variant: one.variant } },
        ...(pond() && one.tree.brooches.length ? [hung(one)] : [])]),
      blocks: () => standing().flatMap((one) => footprint(sprite, one.x, one.y)),
    };
  },
};
