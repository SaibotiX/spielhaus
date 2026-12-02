// rooms/world/www/engine/scene.js — draws one frame of the world: the plane's
// colour, the floor's chunks, then everything that stands or moves, sorted
// from the back of the picture to the front. That order is all the depth
// there is: whoever stands lower on the screen is nearer and is drawn over
// whoever stands higher, so a walker passes behind a tree's crown and in
// front of its trunk without the tree knowing.

// The ring on the ground under what the player can act on right now.
function drawMark(ctx, mark, scale, left, top) {
  const beat = 1 + Math.sin(mark.seconds * 5) * 0.08;
  ctx.save();
  ctx.translate(mark.x * scale - left, mark.y * scale - top);
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.9)';
  ctx.lineWidth = Math.max(2, scale * 0.06);
  ctx.beginPath();
  ctx.ellipse(0, 0, scale * 0.46 * beat, scale * 0.24 * beat, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
}

// actors: what stands or moves, in tiles: {sprite, x, y, pose} with x, y
// where the foot stands, or {y, draw(ctx, to)} for what draws itself (to:
// {scale, left, top}, to turn tiles into the picture's pixels); mark: null
// or {x, y, seconds}, drawn on the ground under everything that stands.
export function drawScene(ctx, { camera, ground, space, color, actors, mark = null }) {
  const { left, top } = camera.corner();
  const view = camera.view();
  const scale = camera.scale;
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, camera.width, camera.height);
  ground.draw(ctx, space, view, left, top);
  if (mark) drawMark(ctx, mark, scale, left, top);
  const standing = ground.standing(space, view).concat(actors);
  standing.sort((a, b) => a.y - b.y);
  const to = { scale, left, top };
  for (const item of standing) {
    if (item.draw) {
      item.draw(ctx, to);
      continue;
    }
    item.sprite.prepare(scale);
    item.sprite.draw(ctx, item.x * scale - left, item.y * scale - top, item.pose);
  }
}
