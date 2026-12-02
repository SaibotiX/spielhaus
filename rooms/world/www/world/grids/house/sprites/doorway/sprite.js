// rooms/world/www/world/grids/house/sprites/doorway/sprite.js — the way out
// of the house: an opening in the south wall with daylight on the sill.

export default {
  kind: 'ground',
  walk: true,
  draw(ctx) {
    ctx.fillStyle = '#4a3d5c';
    ctx.fillRect(0, 0, 1, 1);
    const light = ctx.createLinearGradient(0, 0, 0, 1);
    light.addColorStop(0, '#d4ab74');
    light.addColorStop(1, '#fff6d8');
    ctx.fillStyle = light;
    ctx.fillRect(0.14, 0, 0.72, 1);
    ctx.fillStyle = '#7a5a3a';
    ctx.fillRect(0.08, 0, 0.06, 1);
    ctx.fillRect(0.86, 0, 0.06, 1);
  },
};
