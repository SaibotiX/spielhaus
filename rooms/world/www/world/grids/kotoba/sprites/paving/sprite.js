// rooms/world/www/world/grids/kotoba/sprites/paving/sprite.js — the grove of
// words' pavement: pale stone slabs, some with an impossible triangle carved in.

import { tribar } from '../../../../../shapes/tribar.js';

export default {
  kind: 'ground',
  walk: true,
  draw(ctx, { x, y, chance }) {
    ctx.fillStyle = '#8d93a3';
    ctx.fillRect(0, 0, 1, 1);
    ctx.fillStyle = (x + y) % 2 === 0 ? '#d6dae3' : '#cbd0db';
    ctx.beginPath();
    ctx.roundRect(0.03, 0.03, 0.94, 0.94, 0.08);
    ctx.fill();
    if (chance() > 0.3) return;
    const shape = tribar(5);
    const size = 0.56;
    const flip = chance() < 0.5 ? -1 : 1;
    ctx.save();
    ctx.translate(0.5, 0.5);
    ctx.scale(1, flip);
    ctx.strokeStyle = '#a9afbd';
    ctx.lineWidth = 0.022;
    ctx.lineJoin = 'round';
    for (const face of shape.faces) {
      ctx.beginPath();
      face.forEach(([px, py], index) => {
        const sx = (px - 0.5) * size;
        const sy = (py - shape.height / 2) * size;
        if (index === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
      });
      ctx.closePath();
      ctx.stroke();
    }
    ctx.restore();
  },
};
