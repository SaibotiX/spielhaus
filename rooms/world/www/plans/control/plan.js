// rooms/world/www/plans/control/plan.js — the plan "control": a thing at which
// the player does what another feature of the place offers from afar. A
// screen hangs where nobody reaches it; its control is the projector in
// front of it, at which the film is chosen. The control has no logic of its
// own: it asks the feature it is `of` for its handle ({label, act()}) and
// offers that at its own tile. What it looks like is the grid's business:
// the grid puts a thing on the same tile.

const REACH = 1.6;           // tiles from its tile's middle within which it can be used

export default {
  build({ settings, x, y, find }) {
    const middle = { x: x + 0.5, y: y + 0.5 };
    return {
      offer(player) {
        const distance = Math.hypot(player.x - middle.x, player.y - middle.y);
        const target = find(settings.of);
        const handle = distance <= REACH && target && target.handle ? target.handle() : null;
        return handle ? { ...handle, x: middle.x, y: middle.y + 0.4, distance } : null;
      },
    };
  },
};
