// rooms/world/www/engine/gridmap.js — reads one grid's grid.json: the picture
// of its shape, drawn with letters, and what each letter means.
//
// A grid is a place of the world with one topic. Its file describes the grid
// and nothing around it:
//   title      shown when the player walks in (a trail has none)
//   rows       its shape, one string per row: a blank is no part of the grid
//   legend     what a letter is: {ground: [names, bottom first], thing?,
//              spawn?, door?, gate?, encounter?, rest?, feature?, solid?}
//   encounters who waits where: name -> {opponent, game, difficulty, title,
//              badge}. The letter with `encounter` is where the opponent
//              bars the way (it lets nobody pass within a tile and a half,
//              so it closes a passage three tiles wide); the one with
//              `rest` is where it stands once it has been beaten.
//   features   what can be done here: name -> {plan, ...settings}. A
//              feature is one use of a plan (www/plans/<plan>/: a screen,
//              a tile to plant on); the letter with `feature` puts it on a
//              tile, and every tile that carries the letter is a feature
//              of its own (or, where the plan says so, all of them are
//              one: a pond). The plan says what can be set (its plan.json).
//   wildlife   what lives here: [{kind, count}]
// Where the grid lies (its plane and its top-left corner there) is not in
// its file: the map says that (www/world/world.json), and so do the trails
// that join one grid's `gate` to another's. A `door` names the grid and the
// spawn it leads to, on another plane. The server reads the same files and
// checks all of this at its start (app/game/atlas.py); the page does not
// use a gate, it only walks the trail that the server laid from it.
//
// A name is a sprite folder of the grid itself (world/grids/<id>/sprites/
// <name>), or a path from www/ when it contains a slash: what several grids
// share (the road, world/paths/road) lies outside all of them.
//
// This module only reads and looks things up; it draws nothing and fetches
// nothing, so it runs the same in a test.

export function spriteFolder(gridId, name) {
  return name.includes('/') ? name : `world/grids/${gridId}/sprites/${name}`;
}

// The parsed grid: its cells by position and the lists of what stands in it.
// place: {space, x, y}, where the map puts it; positions are tiles of that
// plane.
export function readGrid(id, data, place) {
  const originX = place.x;
  const originY = place.y;
  const width = Math.max(...data.rows.map((row) => row.length));
  const height = data.rows.length;
  const cells = new Array(width * height).fill(null);
  const grid = {
    id, title: data.title || '', space: place.space, x: originX, y: originY, width, height,
    things: [], doors: [], encounters: [], spawns: {}, wildlife: data.wildlife || [],
    features: [], folders: new Set(),
  };
  const rests = {};
  const stood = {};            // a feature's name -> how many tiles carry it so far
  data.rows.forEach((row, rowIndex) => {
    [...row].forEach((letter, column) => {
      if (letter === ' ') return;
      const entry = data.legend[letter];
      if (!entry) throw new Error(`grid ${id}: the letter "${letter}" is not in the legend`);
      const x = originX + column;
      const y = originY + rowIndex;
      const ground = entry.ground.map((name) => spriteFolder(id, name));
      ground.forEach((folder) => grid.folders.add(folder));
      // bare: a tile with its floor and nothing else on it or about it
      cells[rowIndex * width + column] = { ground, solid: entry.solid === true,
        bare: Object.keys(entry).length === 1 };
      if (entry.thing) {
        const folder = spriteFolder(id, entry.thing);
        grid.folders.add(folder);
        grid.things.push({ folder, x: x + 0.5, y: y + 1 });
      }
      if (entry.spawn) grid.spawns[entry.spawn] = { x: x + 0.5, y: y + 0.5 };
      if (entry.door) grid.doors.push({ x, y, to: entry.door });
      if (entry.rest) rests[entry.rest] = { x: x + 0.5, y: y + 0.5 };
      if (entry.feature) {
        const about = (data.features || {})[entry.feature];
        if (!about) throw new Error(`grid ${id}: no feature "${entry.feature}"`);
        stood[entry.feature] = (stood[entry.feature] || 0) + 1;
        const { plan, ...settings } = about;
        // x, y: its tile; the id is what the page remembers its state under
        grid.features.push({ id: `${id}/${entry.feature}.${stood[entry.feature]}`, name: entry.feature,
          plan, settings, x, y });
      }
      if (entry.encounter) {
        const about = (data.encounters || {})[entry.encounter];
        if (!about) throw new Error(`grid ${id}: no encounter "${entry.encounter}"`);
        const folder = `characters/opponents/${about.opponent}`;
        grid.folders.add(folder);
        grid.encounters.push({ ...about, id: `${id}/${entry.encounter}`, name: entry.encounter, folder,
          x: x + 0.5, y: y + 0.5 });
      }
    });
  });
  grid.encounters.forEach((encounter) => {
    if (!rests[encounter.name]) throw new Error(`grid ${id}: no rest for the encounter "${encounter.name}"`);
    encounter.rest = rests[encounter.name];
  });
  grid.wildlife.forEach((animal) => grid.folders.add(`characters/wildlife/${animal.kind}`));
  grid.cell = (x, y) => {
    const column = x - originX;
    const row = y - originY;
    if (column < 0 || row < 0 || column >= width || row >= height) return null;
    return cells[row * width + column];
  };
  return grid;
}
