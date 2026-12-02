// rooms/world/www/plans/screen/stand.js — a screen as it stands in the world:
// a pale sheet in a dark frame with a cube on each corner, raised on two
// posts that are devil's forks. It is drawn for the size a feature asks
// for, once per scale, like every other thing of the world (engine/
// sprites.js); the film is drawn over the sheet by picture.js.

import { Sprite } from '../../engine/sprites.js';
import { drawBlivet } from '../../shapes/blivet.js';
import { LINE, drawShadow } from '../../shapes/colors.js';
import { drawCube } from '../../shapes/cube.js';
import { drawTribar } from '../../shapes/tribar.js';

const PAD = 0.45;            // tiles of room around the sheet, for its frame
const BORDER = 0.13;         // tiles of frame around the sheet
const POST = ['#b79a7c', '#7d6248'];
const FRAME = '#3a4654';
const SHEET = '#f4f1e8';
const CORNER = ['#dfe3ea', '#b4bac7', '#8d93a3'];

// The stand for a sheet `width` x `height` tiles whose lower edge hangs
// `raise` tiles above the ground. Its foot is the middle of its width on
// the ground; sheetOf() says where the sheet then is.
export function stand(width, height, raise) {
  const middle = PAD + width / 2;
  const ground = PAD + height + raise;
  return new Sprite('plans/screen/stand', {
    kind: 'thing',
    size: [width + 2 * PAD, ground + 0.3],
    foot: [middle, ground],
    draw(ctx) {
      drawShadow(ctx, middle, ground, width);
      for (const side of [-1, 1]) {
        drawBlivet(ctx, { x: middle + side * (width / 2 - 0.6) - 0.18, y: PAD + height, width: 0.36,
          height: raise + 0.06, colors: POST, line: LINE, lineWidth: 0.022 });
      }
      ctx.lineJoin = 'round';
      ctx.strokeStyle = LINE;
      ctx.lineWidth = 0.035;
      ctx.fillStyle = FRAME;
      ctx.beginPath();
      ctx.rect(PAD - BORDER, PAD - BORDER, width + 2 * BORDER, height + 2 * BORDER);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = SHEET;
      ctx.beginPath();
      ctx.rect(PAD, PAD, width, height);
      ctx.fill();
      ctx.stroke();
      // an empty sheet is not blank: a pale impossible triangle waits in its middle
      const mark = Math.min(width, height) * 0.36;
      drawTribar(ctx, { x: middle - mark / 2, y: PAD + height / 2 - mark * 0.43, size: mark,
        colors: ['#ece8dc', '#e4dfd1', '#dbd5c5'] });
      for (const x of [PAD - BORDER / 2, PAD + width + BORDER / 2]) {
        for (const y of [PAD - BORDER / 2, PAD + height + BORDER / 2]) {
          drawCube(ctx, { cx: x, cy: y, a: 0.2, b: 0.095, colors: CORNER, line: LINE, lineWidth: 0.02 });
        }
      }
    },
  });
}

// The sheet of a stand whose foot is at (x, y), in tiles: {x0, y0, x1, y1}.
export function sheetOf(x, y, width, height, raise) {
  return { x0: x - width / 2, y0: y - raise - height, x1: x + width / 2, y1: y - raise };
}
