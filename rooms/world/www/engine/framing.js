// rooms/world/www/engine/framing.js — where the window looks. As a rule it
// looks at the player. But a feature of a place may ask to be kept in sight
// (a screen that shows a film): then the window is put so that it holds
// both, the whole sight and the player, for as long as both fit into it.
// The player walks about freely inside that window. Once the two no longer
// fit, the window goes back to the player, and the feature is told that it
// is out of sight (a screen then shows its film in a window of its own).
//
// Whether the two fit depends on the window's size, so the same walk keeps
// a film in sight on a desk and loses it on a phone. Coming back into sight
// takes a little more room than staying in it (SLACK), so the window does
// not flicker between the two at the edge.
//
// All in tiles; nothing here draws or remembers, so it is the same in a test.

const EDGE = 0.3;            // tiles kept free between what is framed and the window's edge
const SLACK = 0.5;           // extra tiles needed to come back into sight
// the room the player's picture takes around the spot it stands on
const BODY = { left: 0.7, right: 0.7, up: 1.6, down: 0.4 };

// What the window must hold: the player and the sight `rect`, with `top`
// tiles kept free above the sight and `bottom` more below the player:
// {x0, y0, x1, y1}.
function both(player, rect, top, bottom) {
  return {
    x0: Math.min(rect.x0, player.x - BODY.left) - EDGE,
    x1: Math.max(rect.x1, player.x + BODY.right) + EDGE,
    y0: Math.min(rect.y0 - top, player.y - BODY.up) - EDGE,
    y1: Math.max(rect.y1, player.y + BODY.down + bottom) + EDGE,
  };
}

// view: {width, height, top?, bottom?, left?, right?}, the window in tiles,
// and how many tiles at its edges something lies over the world. At its top
// and bottom that is little (the game's buttons; the button for what can be
// done here): as far as the window has the room, the player is kept above
// what lies at the bottom and the sight below what lies at the top; where it
// has not, they may lie over the sight's edge rather than the sight be
// lost. At a side it is much (the phone, taken out): the window is then
// only as wide as what stays free, and its middle is the middle of that.
// player: {x, y}; sight: null, or {rect: {x0, y0, x1, y1} to keep in the
// window, lean: {x, y}: where the player stands in the window once the
// sight is lost, as shares of the window away from its middle (a film's
// own window covers a part of it; of what is free of it, where something
// lies at a side)}; framed: whether the sight was in the window until now.
// Answers {x, y, fits}: the middle of the window, and whether it holds the
// sight.
export function frame(view, player, sight, framed) {
  const wide = view.width - (view.left || 0) - (view.right || 0);     // what of the window's width is free
  const shift = ((view.right || 0) - (view.left || 0)) / 2;           // from the middle of that to the window's own
  if (!sight) return { x: player.x + shift, y: player.y, fits: false };
  const { rect, lean = { x: 0, y: 0 } } = sight;
  const need = framed ? 0 : SLACK;
  const tight = both(player, rect, 0, 0);
  const spare = view.height - need - (tight.y1 - tight.y0);
  if (tight.x1 - tight.x0 + need > wide || spare < 0) {
    return { x: player.x - lean.x * wide + shift, y: player.y - lean.y * view.height, fits: false };
  }
  // the room that is left goes to the player's feet first, then to the sight's top
  const bottom = Math.min(Math.max(0, (view.bottom || 0) - BODY.down - EDGE), spare);
  const held = both(player, rect, Math.min(view.top || 0, spare - bottom), bottom);
  // as near to the player as holding both allows
  const between = (value, low, high) => Math.max(low, Math.min(value, high));
  return {
    x: between(player.x, held.x1 - wide / 2, held.x0 + wide / 2) + shift,
    y: between(player.y, held.y1 - view.height / 2, held.y0 + view.height / 2),
    fits: true,
  };
}
