// rooms/world/www/games/vocabulary/shape.js — the shape a duel is fought
// over, as a picture: an impossible triangle whose band is the player's colour
// from the left and the opponent's from the right. Where the two meet moves
// with every answer; whoever colours the whole band has won.

import { traceBand, tribar } from '../../shapes/tribar.js';

const LIGHT = ['rgba(255, 255, 255, 0.22)', 'rgba(255, 255, 255, 0)', 'rgba(0, 0, 0, 0.2)'];

// Draw the shape into the square canvas context `ctx` of `size` pixels.
// share: the player's part, 0..1. colors: {player, opponent, line}.
export function drawShape(ctx, size, share, colors) {
  const pad = size * 0.06;
  const width = size - pad * 2;
  const shape = tribar(5);
  const top = (size - shape.height * width) / 2;
  const at = ([x, y]) => [pad + x * width, top + y * width];
  const [middleX, middleY] = at(shape.centre);
  ctx.clearRect(0, 0, size, size);
  ctx.save();
  traceBand(ctx, { x: pad, y: top, size: width });
  ctx.clip('evenodd');
  ctx.fillStyle = colors.opponent;
  ctx.fillRect(0, 0, size, size);
  // the player's part opens from the left, evenly up and down
  ctx.fillStyle = colors.player;
  ctx.beginPath();
  ctx.moveTo(middleX, middleY);
  ctx.arc(middleX, middleY, size, Math.PI * (1 - share), Math.PI * (1 + share));
  ctx.closePath();
  ctx.fill();
  ctx.restore();
  ctx.lineJoin = 'round';
  ctx.lineWidth = Math.max(2, size * 0.014);
  ctx.strokeStyle = colors.line;
  shape.faces.forEach((face, index) => {
    ctx.beginPath();
    face.map(at).forEach(([x, y], corner) => (corner === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
    ctx.closePath();
    ctx.fillStyle = LIGHT[index];
    ctx.fill();
    ctx.stroke();
  });
}
